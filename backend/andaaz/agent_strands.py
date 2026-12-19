"""Strands Agents SDK wrapper for recipe synthesis (all strands imports isolated here)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Literal  # Any: wraps untyped Strands tool decorators & test agent factory

from pydantic import ValidationError
from strands import Agent, tool
from strands.models import BedrockModel
from strands.models.gemini import GeminiModel
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from andaaz.config import Settings
from andaaz.errors import ConfigError, ProviderError, map_boto_error
from andaaz.logging_conf import get_logger, log_stage
from andaaz.schemas import (
    DraftRecipe,
    Recipe,
    RecipeStep,
    Segment,
    Uncertainty,
    VisualEvent,
    repair_uncertainties,
)
from andaaz.utils.vague import find_vague_terms

logger = get_logger("agent_strands")

MAX_STRUCTURED_OUTPUT_ATTEMPTS = 3

SYSTEM_PROMPT = """You are Andaaz Se, a culinary assistant preserving Dadi's Hinglish wisdom.
Use the provided tools (`get_transcript`, `get_visual`, `flag_uncertainty`) to inspect the entire
cooking timeline and synthesize a beginner-friendly recipe.

Rules:
1. Align speech segments and visual events by timestamp.
2. Keep sensory cues (e.g. "jab tak gajar gehre laal na ho jaye", oil shimmer, steam) in `cues`.
3. Keep `qty` in Dadi's original wording when a quantity is vague (e.g. "thoda sa", "andaza se").
4. NEVER invent gram or ml measurements for vague terms unless supported by visual evidence;
   if visual evidence supports an estimate, put it in `Uncertainty.interpretation` with
   `confidence` <= "medium", and keep `qty` as Dadi's original phrase.
   If visual events are empty or "local stub", set both `evidence` and `interpretation` to null.
5. Call `flag_uncertainty` for every vague term, citing the nearest visual evidence and timestamp.
6. Write for a beginner in clean English while retaining meaningful Hinglish terms.
7. Extract EVERY cooking action sentence (even if ASR Hindi spelling is noisy) as one `RecipeStep`
   with `spoken`, `start`, and `end`, and extract EVERY ingredient and tool mentioned. Put
   greeting/hook lines in `intro` and closing CTA lines in `notes`, not in `steps`.
"""


def _truncate(value: object, max_len: int = 80) -> str:
    text = str(value)
    return text if len(text) <= max_len else f"{text[: max_len - 3]}..."


@dataclass
class AgentContext:
    """Mutable tool context shared across a single Strands agent invocation."""

    segments: list[Segment]
    events: list[VisualEvent]
    uncertainties: list[tuple[float | None, Uncertainty]] = field(default_factory=list)
    tool_calls: int = 0


def build_agent_tools(ctx: AgentContext) -> list[Any]:
    """Create Strands tool functions bound to the given AgentContext."""

    @tool
    def get_transcript(start: float, end: float) -> list[dict[str, Any]]:
        """Return transcript segments overlapping [start, end] seconds."""
        ctx.tool_calls += 1
        logger.info(
            "agent_tool_call",
            extra={
                "stage": "agent",
                "extra_data": {"tool": "get_transcript", "start": start, "end": end},
            },
        )
        return [seg.model_dump() for seg in ctx.segments if seg.end >= start and seg.start <= end]

    @tool
    def get_visual(start: float, end: float) -> list[dict[str, Any]]:
        """Return visual frame events within [start, end] seconds."""
        ctx.tool_calls += 1
        logger.info(
            "agent_tool_call",
            extra={
                "stage": "agent",
                "extra_data": {"tool": "get_visual", "start": start, "end": end},
            },
        )
        return [ev.model_dump() for ev in ctx.events if start <= ev.timestamp <= end]

    @tool
    def flag_uncertainty(
        term: str,
        interpretation: str | None = None,
        evidence: str | None = None,
        confidence: Literal["low", "medium", "high"] = "low",
        timestamp: float | None = None,
    ) -> str:
        """Record a vague culinary term with optional visual evidence and confidence."""
        ctx.tool_calls += 1
        logger.info(
            "agent_tool_call",
            extra={
                "stage": "agent",
                "extra_data": {
                    "tool": "flag_uncertainty",
                    "term": _truncate(term, 40),
                    "interpretation": _truncate(interpretation, 60),
                    "evidence": _truncate(evidence, 60),
                    "confidence": confidence,
                    "timestamp": timestamp,
                },
            },
        )
        uncertainty = Uncertainty(
            term=term,
            interpretation=interpretation,
            evidence=evidence,
            confidence=confidence,
        )
        ctx.uncertainties.append((timestamp, uncertainty))
        return f"Recorded uncertainty for '{term}' (confidence={confidence})."

    return [get_transcript, get_visual, flag_uncertainty]


def _find_target_step(
    steps: list[RecipeStep],
    timestamp: float | None,
    uncertainty: Uncertainty,
) -> RecipeStep | None:
    """Locate the step matching a flagged uncertainty by timestamp span or spoken term."""
    if timestamp is not None:
        for step in steps:
            if (
                step.start is not None
                and step.end is not None
                and step.start <= timestamp <= step.end
            ):
                return step

    unc_terms = set(find_vague_terms(uncertainty.term) or [uncertainty.term.lower()])
    for step in steps:
        if unc_terms & set(find_vague_terms(step.spoken)):
            return step

    if timestamp is not None:
        distance_step_pairs = [
            (abs((step.start or 0.0) - timestamp), step) for step in steps if step.start is not None
        ]
        if distance_step_pairs:
            distance_step_pairs.sort(key=lambda pair: pair[0])
            return distance_step_pairs[0][1]

    return None


def merge_flagged_uncertainties(
    draft: DraftRecipe,
    flagged: list[tuple[float | None, Uncertainty]],
) -> DraftRecipe:
    """Merge tool-recorded uncertainties into matching RecipeSteps without duplicates."""
    for timestamp, uncertainty in flagged:
        target_step = _find_target_step(draft.steps, timestamp, uncertainty)
        if target_step is None:
            continue
        existing = {u.term.lower() for u in target_step.uncertainties}
        if uncertainty.term.lower() not in existing:
            target_step.uncertainties.append(uncertainty)
    return draft


def _is_retryable_strands_exc(exc: BaseException) -> bool:
    if isinstance(exc, ProviderError):
        return exc.retryable
    name = type(exc).__name__
    msg = str(exc)
    return (
        "Throttl" in name
        or "Network" in name
        or "503" in msg
        or "429" in msg
        or "UNAVAILABLE" in msg
    )


@retry(
    stop=stop_after_attempt(4),
    wait=wait_exponential(multiplier=1, min=2, max=10),
    retry=retry_if_exception(_is_retryable_strands_exc),
    reraise=True,
)
def _call_agent_with_backoff(agent: Any, prompt: str, service: str) -> Any:
    try:
        return agent(prompt)
    except Exception as exc:
        if _is_retryable_strands_exc(exc):
            raise ProviderError(
                service=service,
                code=type(exc).__name__,
                retryable=True,
                message=str(exc),
            ) from exc
        if service == "bedrock":
            raise map_boto_error("bedrock", exc) from exc
        raise


def _invoke_with_structured_retry(
    agent: Any,
    initial_prompt: str,
    service: str = "bedrock",
) -> tuple[Any, DraftRecipe]:
    """Call Strands agent and retry with a corrective prompt on malformed structured output.

    Why: Models occasionally omit a required field or return malformed JSON on the first pass;
    retrying with the Pydantic validation error recovers cleanly without crashing the pipeline.
    """
    current_prompt = initial_prompt
    last_error: Exception | None = None
    for attempt in range(1, MAX_STRUCTURED_OUTPUT_ATTEMPTS + 1):
        try:
            result = _call_agent_with_backoff(agent, current_prompt, service)
        except (ValidationError, ValueError) as exc:
            last_error = exc
            logger.warning(
                "structured_output_retry",
                extra={"stage": "agent", "extra_data": {"attempt": attempt, "error": str(exc)}},
            )
            current_prompt = (
                f"Your previous structured output failed validation: {exc}. "
                "Please return a valid DraftRecipe matching the required schema."
            )
            continue
        except ProviderError:
            raise
        except Exception as exc:
            raise ProviderError(
                service=service,
                code=type(exc).__name__,
                retryable=False,
                message=str(exc),
            ) from exc

        raw_output = getattr(result, "structured_output", None)
        if raw_output is None:
            last_error = ValueError("Agent returned no structured_output.")
        else:
            try:
                draft = (
                    raw_output
                    if isinstance(raw_output, DraftRecipe)
                    else DraftRecipe.model_validate(raw_output)
                )
                return result, draft
            except (ValidationError, ValueError) as exc:
                last_error = exc

        logger.warning(
            "structured_output_retry",
            extra={"stage": "agent", "extra_data": {"attempt": attempt, "error": str(last_error)}},
        )
        current_prompt = (
            f"Your previous structured output failed validation: {last_error}. "
            "Please return a valid DraftRecipe matching the required schema."
        )

    raise ProviderError(
        service=service,
        code="StructuredOutputInvalid",
        retryable=False,
        message=(
            f"Structured output remained invalid after {MAX_STRUCTURED_OUTPUT_ATTEMPTS} "
            f"attempts: {last_error}"
        ),
    )


class StrandsBedrockAgentProvider:
    """Recipe synthesis using Strands Agents SDK (Bedrock or Gemini model)."""

    name = "strands"

    def __init__(self, settings: Settings, agent_factory: Any | None = None) -> None:
        self.settings = settings
        self._agent_factory = agent_factory

    def _build_model(self) -> Any:
        if self.settings.llm_provider == "gemini":
            key = (
                self.settings.gemini_api_key.strip() or os.environ.get("GOOGLE_API_KEY", "").strip()
            )
            if not key:
                raise ConfigError(
                    "GEMINI_API_KEY (or GOOGLE_API_KEY) must be set when LLM_PROVIDER=gemini."
                )
            return GeminiModel(
                client_args={"api_key": key},
                model_id=self.settings.gemini_model,
                params={"temperature": 0.1},
            )
        return BedrockModel(
            region_name=self.settings.aws_region,
            model_id=self.settings.bedrock_llm_model_id,
            temperature=0.1,
        )

    def _create_agent(self, ctx: AgentContext) -> Any:
        if self._agent_factory is not None:
            return self._agent_factory(ctx, build_agent_tools(ctx))
        return Agent(
            model=self._build_model(),
            tools=build_agent_tools(ctx),
            system_prompt=SYSTEM_PROMPT,
            structured_output_model=DraftRecipe,
        )

    def synthesize_recipe(
        self,
        segments: list[Segment],
        events: list[VisualEvent],
        job_id: str,
        providers: dict[str, str],
    ) -> Recipe:
        """Run Strands agent with structured DraftRecipe output, merge uncertainties, and repair."""
        ctx = AgentContext(segments=segments, events=events)
        max_ts = max([*(s.end for s in segments), *(e.timestamp for e in events), 60.0])
        model_id = (
            self.settings.gemini_model
            if self.settings.llm_provider == "gemini"
            else self.settings.bedrock_llm_model_id
        )
        service = "gemini" if self.settings.llm_provider == "gemini" else "bedrock"

        with log_stage(
            logger,
            "agent",
            provider=self.name,
            model_id=model_id,
        ) as meta:
            agent = self._create_agent(ctx)
            prompt = (
                f"Synthesize a complete beginner-friendly recipe for job '{job_id}'. "
                f"The video spans 0.0s to {max_ts:.1f}s with {len(segments)} transcript segments "
                f"and {len(events)} visual events. Call `get_transcript` and `get_visual` to "
                "inspect the full timeline, call `flag_uncertainty` for every vague quantity, "
                "and return the structured recipe."
            )
            result, draft = _invoke_with_structured_retry(agent, prompt, service=service)
            draft.job_id = job_id
            draft.providers = providers
            merge_flagged_uncertainties(draft, ctx.uncertainties)
            recipe = repair_uncertainties(draft)

            usage = getattr(getattr(result, "metrics", None), "accumulated_usage", None) or {}
            meta["tool_calls"] = ctx.tool_calls
            meta["input_tokens"] = usage.get("inputTokens", 0)
            meta["output_tokens"] = usage.get("outputTokens", 0)
            meta["uncertainties"] = recipe.uncertainty_count
            return recipe
