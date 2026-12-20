"""Strands Agents SDK wrapper for recipe synthesis (all strands imports isolated here)."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import (  # Any: wraps untyped Strands tool decorators & test agent factory
    Any,
    Literal,
    TypeVar,
)

import boto3
import openai
from botocore.config import Config as BotoConfig
from pydantic import BaseModel, ValidationError
from strands import Agent, tool
from strands.models import BedrockModel
from strands.models.gemini import GeminiModel
from strands.models.openai import OpenAIModel
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from andaaz.agent_stages import (
    STAGE1_NORMALIZATION_PROMPT,
    STAGE2_SEGMENTATION_PROMPT,
    STAGE3_EXTRACTION_PROMPT,
    ExtractionPlan,
    NormalizationPlan,
    NormalizedSentence,
    SegmentationPlan,
    assemble_recipe_from_stages,
    run_with_single_retry,
    validate_and_ground_extraction,
    validate_normalization,
    validate_segmentation,
)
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
from andaaz.utils.alignment import build_sentences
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
        or "Timeout" in name
        or "503" in msg
        or "429" in msg
        or "UNAVAILABLE" in msg
        or "RESOURCE_EXHAUSTED" in msg
        or "timed out" in msg.lower()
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
    except (ValidationError, ValueError):
        raise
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


TModel = TypeVar("TModel", bound=BaseModel)


def _invoke_typed_output(
    agent: Any,
    initial_prompt: str,
    schema: type[TModel],
    service: str = "bedrock",
) -> tuple[Any, TModel]:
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
                f"Please return a valid {schema.__name__} matching the required schema."
            )
            continue
        except ProviderError:
            raise
        except Exception as exc:
            msg = str(exc)
            lowered = msg.lower()
            if (
                "tool call validation failed" in lowered
                or "did not match schema" in lowered
                or "failed to parse tool call arguments" in lowered
                or "failed to validate json" in lowered
                or "tool_use_failed" in lowered
            ):
                last_error = exc
                logger.warning(
                    "structured_output_retry",
                    extra={"stage": "agent", "extra_data": {"attempt": attempt, "error": msg}},
                )
                current_prompt = (
                    f"Your previous tool call failed schema/JSON validation: {msg}. "
                    f"Please return a valid {schema.__name__} matching EVERY required field name, "
                    "and escape any inner double quotes in strings."
                )
                continue
            raise ProviderError(
                service=service,
                code=type(exc).__name__,
                retryable=False,
                message=msg,
            ) from exc

        raw_output = getattr(result, "structured_output", None)
        if raw_output is None:
            raw_text = str(result or "")
            start, end = raw_text.find("{"), raw_text.rfind("}")
            if start != -1 and end > start:
                try:
                    parsed = schema.model_validate_json(raw_text[start : end + 1])
                    return result, parsed
                except (ValidationError, ValueError) as exc:
                    last_error = exc
            else:
                last_error = ValueError("Agent returned no structured_output.")
        else:
            try:
                parsed = (
                    raw_output
                    if isinstance(raw_output, schema)
                    else schema.model_validate(raw_output)
                )
                return result, parsed
            except (ValidationError, ValueError) as exc:
                last_error = exc

        logger.warning(
            "structured_output_retry",
            extra={"stage": "agent", "extra_data": {"attempt": attempt, "error": str(last_error)}},
        )
        current_prompt = (
            f"Your previous structured output failed validation: {last_error}. "
            f"Please return a valid {schema.__name__} matching the required schema."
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


def _invoke_with_structured_retry(
    agent: Any,
    initial_prompt: str,
    service: str = "bedrock",
) -> tuple[Any, DraftRecipe]:
    """Typed convenience wrapper for single-shot DraftRecipe structured output."""
    result, draft = _invoke_typed_output(agent, initial_prompt, DraftRecipe, service=service)
    return result, draft


def _accumulate_usage(totals: dict[str, int], result: Any) -> None:
    usage = getattr(getattr(result, "metrics", None), "accumulated_usage", None) or {}
    totals["input_tokens"] += int(usage.get("inputTokens", 0))
    totals["output_tokens"] += int(usage.get("outputTokens", 0))


def _format_indexed_sentences(sentences: list[Segment]) -> str:
    return "\n".join(
        f"[{idx}] ({seg.start:.1f}s-{seg.end:.1f}s) {seg.text}" for idx, seg in enumerate(sentences)
    )


def _format_normalized_lines(sentences: list[Segment], norm_plan: NormalizationPlan) -> str:
    norm_by_idx = {item.index: item.normalized for item in norm_plan.sentences}
    return "\n".join(
        f"[{idx}] ({seg.start:.1f}s-{seg.end:.1f}s) {norm_by_idx.get(idx, seg.text)}"
        for idx, seg in enumerate(sentences)
    )


def _format_visual_events(events: list[VisualEvent]) -> str:
    if not events:
        return "No visual events."
    return "\n".join(
        f"[{ev.timestamp:.1f}s] {_truncate(ev.description, 120)} "
        f"(cues: {', '.join(ev.cues[:3]) or 'none'})"
        for ev in events
    )


@dataclass
class _GroqStageMetrics:
    accumulated_usage: dict[str, int]


@dataclass
class _GroqStageResult:
    structured_output: Any
    metrics: _GroqStageMetrics


class _GroqJsonStageAgent:
    """Direct JSON-mode runner for Groq to avoid Strands tool-call schema rejections."""

    def __init__(
        self,
        api_key: str,
        model_id: str,
        schema: type[BaseModel],
        system_prompt: str,
        client: Any | None = None,
    ) -> None:
        self._client = client or openai.OpenAI(
            api_key=api_key,
            base_url="https://api.groq.com/openai/v1",
            timeout=45.0,
        )
        self._model_id = model_id
        self._schema = schema
        self._system_prompt = (
            f"{system_prompt}\n"
            "Return ONLY a valid JSON object matching this JSON Schema:\n"
            f"{json.dumps(schema.model_json_schema())}"
        )

    def __call__(self, prompt: str) -> _GroqStageResult:
        try:
            resp = self._client.chat.completions.create(
                model=self._model_id,
                temperature=0.1,
                max_tokens=3000,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": self._system_prompt},
                    {"role": "user", "content": prompt},
                ],
            )
            content = resp.choices[0].message.content or "{}"
        except openai.BadRequestError as exc:
            if "failed to validate json" not in str(exc).lower():
                raise
            # Fallback without strict response_format if Groq rejects a long reasoning generation.
            resp = self._client.chat.completions.create(
                model=self._model_id,
                temperature=0.1,
                max_tokens=3000,
                messages=[
                    {"role": "system", "content": self._system_prompt},
                    {"role": "user", "content": prompt},
                ],
            )
            raw = resp.choices[0].message.content or "{}"
            start, end = raw.find("{"), raw.rfind("}")
            content = raw[start : end + 1] if start != -1 and end > start else raw

        parsed = self._schema.model_validate_json(content)
        usage = getattr(resp, "usage", None)
        return _GroqStageResult(
            structured_output=parsed,
            metrics=_GroqStageMetrics(
                accumulated_usage={
                    "inputTokens": int(getattr(usage, "prompt_tokens", 0) or 0),
                    "outputTokens": int(getattr(usage, "completion_tokens", 0) or 0),
                }
            ),
        )


_BEDROCK_SCHEMA_HINTS: dict[str, str] = {
    "NormalizationPlan": (
        '{"sentences": [{"index": 0, "spoken": "<raw text>", "normalized": "<cleaned text>"}]}'
    ),
    "SegmentationPlan": (
        '{"ranges": [{"start_idx": 0, "end_idx": 0, "kind": "intro", '
        '"instruction": "<English summary>", "cues": []}, '
        '{"start_idx": 1, "end_idx": 3, "kind": "action", '
        '"instruction": "<English cooking step>", "cues": ["<sensory cue>"]}], '
        '"dropped_indices": []}'
    ),
    "ExtractionPlan": (
        '{"name": "<dish name>", "servings": null, "ingredients": [{"item": "<name>", '
        '"qty": "<spoken qty or not stated>", "note": null, "quantity_kind": "vague", '
        '"quantity_text": "<verbatim>", "source_span": "<sentence>"}], '
        '"tools": ["<tool>"], "notes": ["<tip>"]}'
    ),
}


class _BedrockJsonStageAgent:
    """Direct Bedrock converse() JSON runner for reliable, bounded-timeout 3-stage calls."""

    def __init__(
        self,
        region_name: str,
        model_id: str,
        schema: type[BaseModel],
        system_prompt: str,
        client: Any | None = None,
    ) -> None:
        self._client = client or boto3.client(
            "bedrock-runtime",
            region_name=region_name,
            config=BotoConfig(read_timeout=45, connect_timeout=10, retries={"max_attempts": 2}),
        )
        self._model_id = model_id
        self._schema = schema
        hint = _BEDROCK_SCHEMA_HINTS.get(schema.__name__, "{}")
        self._system_prompt = (
            f"{system_prompt}\n"
            "Return ONLY a valid JSON object (NOT a JSON Schema, NO $defs, NO markdown) "
            f"matching this exact shape:\n{hint}"
        )

    def __call__(self, prompt: str) -> _GroqStageResult:
        resp = self._client.converse(
            modelId=self._model_id,
            system=[{"text": self._system_prompt}],
            messages=[{"role": "user", "content": [{"text": prompt}]}],
            inferenceConfig={"temperature": 0.1, "maxTokens": 8192},
        )
        blocks = resp.get("output", {}).get("message", {}).get("content", [])
        raw = "".join(str(b.get("text", "")) for b in blocks if isinstance(b, dict)).strip()
        if raw.startswith("```"):
            raw = "\n".join(
                line for line in raw.splitlines() if not line.strip().startswith("```")
            ).strip()
        start, end = raw.find("{"), raw.rfind("}")
        content = raw[start : end + 1] if start != -1 and end > start else raw
        parsed = self._schema.model_validate_json(content)
        usage = resp.get("usage") or {}
        return _GroqStageResult(
            structured_output=parsed,
            metrics=_GroqStageMetrics(
                accumulated_usage={
                    "inputTokens": int(usage.get("inputTokens", 0) or 0),
                    "outputTokens": int(usage.get("outputTokens", 0) or 0),
                }
            ),
        )


class StrandsBedrockAgentProvider:
    """Recipe synthesis using Strands Agents SDK (Bedrock or Gemini model)."""

    name = "strands"

    def __init__(
        self,
        settings: Settings,
        agent_factory: Any | None = None,
        stage_agent_factory: Any | None = None,
    ) -> None:
        self.settings = settings
        self._agent_factory = agent_factory
        self._stage_agent_factory = stage_agent_factory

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
                client_args={"api_key": key, "http_options": {"timeout": 45_000}},
                model_id=self.settings.gemini_model,
                params={"temperature": 0.1},
            )
        if self.settings.llm_provider == "groq":
            key = self.settings.groq_api_key.strip() or os.environ.get("GROQ_API_KEY", "").strip()
            if not key:
                raise ConfigError("GROQ_API_KEY must be set when LLM_PROVIDER=groq.")
            return OpenAIModel(
                client_args={
                    "api_key": key,
                    "base_url": "https://api.groq.com/openai/v1",
                    "timeout": 45.0,
                },
                model_id=self.settings.groq_model,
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

    def _create_stage_agent(
        self,
        schema: type[BaseModel],
        system_prompt: str,
        ctx: AgentContext,
        tools: list[Any],
    ) -> Any:
        if self._stage_agent_factory is not None:
            return self._stage_agent_factory(schema, ctx, tools)
        if self.settings.llm_provider == "groq":
            key = self.settings.groq_api_key.strip() or os.environ.get("GROQ_API_KEY", "").strip()
            if not key:
                raise ConfigError("GROQ_API_KEY must be set when LLM_PROVIDER=groq.")
            return _GroqJsonStageAgent(
                api_key=key,
                model_id=self.settings.groq_model,
                schema=schema,
                system_prompt=system_prompt,
            )
        if self.settings.llm_provider == "bedrock":
            return _BedrockJsonStageAgent(
                region_name=self.settings.aws_region,
                model_id=self.settings.bedrock_llm_model_id,
                schema=schema,
                system_prompt=system_prompt,
            )
        return Agent(
            model=self._build_model(),
            tools=tools,
            system_prompt=system_prompt,
            structured_output_model=schema,
        )

    def _run_three_stage(
        self,
        ctx: AgentContext,
        job_id: str,
        providers: dict[str, str],
        service: str,
        totals: dict[str, int],
    ) -> Recipe:
        sentences = build_sentences(ctx.segments)
        _, get_visual, flag_uncertainty = build_agent_tools(ctx)
        raw_lines = _format_indexed_sentences(sentences)

        def run_norm(err: str | None) -> NormalizationPlan:
            agent = self._create_stage_agent(
                NormalizationPlan, STAGE1_NORMALIZATION_PROMPT, ctx, []
            )
            prompt = f"Normalize these Hinglish cooking sentences:\n{raw_lines}"
            if err:
                prompt += f"\nFix these validation errors: {err}"
            res, plan = _invoke_typed_output(agent, prompt, NormalizationPlan, service=service)
            _accumulate_usage(totals, res)
            return plan

        try:
            norm_plan, _ = run_with_single_retry(
                "normalization",
                invoke=run_norm,
                validate=validate_normalization,
                raise_on_failure=False,
            )
        except ProviderError as exc:
            logger.warning(
                "normalization_fallback_identity",
                extra={"stage": "agent", "extra_data": {"error": str(exc)[:160]}},
            )
            norm_plan = NormalizationPlan(
                sentences=[
                    NormalizedSentence(index=i, spoken=s.text, normalized=s.text)
                    for i, s in enumerate(sentences)
                ]
            )
        norm_lines = _format_normalized_lines(sentences, norm_plan)

        def run_seg(err: str | None) -> SegmentationPlan:
            agent = self._create_stage_agent(
                SegmentationPlan, STAGE2_SEGMENTATION_PROMPT, ctx, [get_visual]
            )
            visual_lines = _format_visual_events(ctx.events)
            prompt = (
                f"Classify and group all {len(sentences)} sentences "
                f"(indices 0..{len(sentences) - 1}). Align cooking actions with these visual "
                f"events (or call `get_visual` if available):\n{visual_lines}\n\n"
                f"Sentences:\n{norm_lines}"
            )
            if err:
                prompt += f"\nFix these validation errors: {err}"
            res, plan = _invoke_typed_output(agent, prompt, SegmentationPlan, service=service)
            _accumulate_usage(totals, res)
            return plan

        seg_plan, _ = run_with_single_retry(
            "segmentation",
            invoke=run_seg,
            validate=lambda p: validate_segmentation(p, len(sentences)),
            raise_on_failure=False,
        )
        if sentences and not any(
            r.kind in {"action", "ingredient_mention"} for r in seg_plan.ranges
        ):
            from andaaz.agent_stages import StepRange

            seg_plan = SegmentationPlan(
                ranges=[
                    StepRange(
                        start_idx=idx,
                        end_idx=idx,
                        kind="action",
                        instruction=sentences[idx].text,
                    )
                    for idx in range(len(sentences))
                ]
            )

        transcript_text = " ".join(s.text for s in sentences)
        normalized_text = " ".join(n.normalized for n in norm_plan.sentences)
        visual_lines = _format_visual_events(ctx.events)
        grounding_corpus = f"{transcript_text} {normalized_text} {visual_lines}".strip()

        def run_ext(err: str | None) -> ExtractionPlan:
            ext_agent = self._create_stage_agent(
                ExtractionPlan, STAGE3_EXTRACTION_PROMPT, ctx, [get_visual, flag_uncertainty]
            )
            ext_prompt = (
                "Extract dish name, servings, ingredients (verbatim quantities and source_span), "
                f"tools, and notes.\nVisual events:\n{visual_lines}\n\n"
                f"Sentences:\n{norm_lines}"
            )
            if err:
                ext_prompt += f"\nFix these validation errors: {err}"
            res3, raw_ext = _invoke_typed_output(
                ext_agent, ext_prompt, ExtractionPlan, service=service
            )
            _accumulate_usage(totals, res3)
            return raw_ext

        raw_ext_plan, _ = run_with_single_retry(
            "extraction",
            invoke=run_ext,
            validate=lambda p: validate_and_ground_extraction(p, grounding_corpus)[1],
            raise_on_failure=False,
        )
        ext_plan, _ = validate_and_ground_extraction(raw_ext_plan, grounding_corpus)

        recipe = assemble_recipe_from_stages(
            sentences=sentences,
            norm_plan=norm_plan,
            seg_plan=seg_plan,
            ext_plan=ext_plan,
            events=ctx.events,
            job_id=job_id,
            providers=providers,
        )
        draft = DraftRecipe(**recipe.model_dump())
        merge_flagged_uncertainties(draft, ctx.uncertainties)
        return repair_uncertainties(draft)

    def synthesize_recipe(
        self,
        segments: list[Segment],
        events: list[VisualEvent],
        job_id: str,
        providers: dict[str, str],
    ) -> Recipe:
        """Run Strands agent (3-stage grounded flow by default) and repair uncertainties."""
        ctx = AgentContext(segments=segments, events=events)
        if self.settings.llm_provider == "gemini":
            model_id = self.settings.gemini_model
            service = "gemini"
        elif self.settings.llm_provider == "groq":
            model_id = self.settings.groq_model
            service = "groq"
        else:
            model_id = self.settings.bedrock_llm_model_id
            service = "bedrock"

        with log_stage(
            logger,
            "agent",
            provider=self.name,
            model_id=model_id,
        ) as meta:
            if self._agent_factory is not None:
                max_ts = max([*(s.end for s in segments), *(e.timestamp for e in events), 60.0])
                agent = self._create_agent(ctx)
                prompt = (
                    f"Synthesize a complete beginner-friendly recipe for job '{job_id}'. "
                    f"The video spans 0.0s to {max_ts:.1f}s with {len(segments)} transcript "
                    f"segments and {len(events)} visual events. Call `get_transcript` and "
                    "inspect the full timeline, call `flag_uncertainty` for every vague quantity, "
                    "and return the structured recipe."
                )
                result, draft = _invoke_with_structured_retry(agent, prompt, service=service)
                draft.job_id = job_id
                draft.providers = providers
                merge_flagged_uncertainties(draft, ctx.uncertainties)
                recipe = repair_uncertainties(draft)
                usage = getattr(getattr(result, "metrics", None), "accumulated_usage", None) or {}
                meta["input_tokens"] = usage.get("inputTokens", 0)
                meta["output_tokens"] = usage.get("outputTokens", 0)
            else:
                totals = {"input_tokens": 0, "output_tokens": 0}
                recipe = self._run_three_stage(ctx, job_id, providers, service, totals)
                meta["input_tokens"] = totals["input_tokens"]
                meta["output_tokens"] = totals["output_tokens"]

            meta["tool_calls"] = ctx.tool_calls
            meta["uncertainties"] = recipe.uncertainty_count
            return recipe
