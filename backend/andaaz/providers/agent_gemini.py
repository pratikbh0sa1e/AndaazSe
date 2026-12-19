"""Google Gemini REST recipe synthesizer (non-AWS LLM option)."""

from __future__ import annotations

import json
import os
from typing import Any  # Any: accepts optional injected httpx client for offline tests

import httpx
from pydantic import ValidationError
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from andaaz.config import Settings
from andaaz.errors import ConfigError, ProviderError
from andaaz.logging_conf import get_logger, log_stage
from andaaz.schemas import (
    DraftRecipe,
    Recipe,
    Segment,
    VisualEvent,
    repair_uncertainties,
)
from andaaz.utils.alignment import build_sentences

logger = get_logger("providers.agent_gemini")

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
MAX_JSON_ATTEMPTS = 2
REQUEST_TIMEOUT_S = 90.0

_SYSTEM_PROMPT = """You are Andaaz Se, a culinary assistant preserving Dadi's Hinglish wisdom.
Return ONLY a single JSON object matching this schema:
{
  "name": "string",
  "servings": "string or null",
  "intro": ["string"],
  "ingredients": [
    {
      "item": "string",
      "qty": "string (verbatim or canonical vague term like thoda/andaza/lagbhag, or 'not stated')",
      "note": "string or null",
      "quantity_kind": "exact|approximate|vague|unspecified",
      "quantity_text": "string or null (verbatim from transcript)",
      "source_span": "string or null",
      "uncertainties": [
        {
          "term": "string",
          "interpretation": "string or null",
          "evidence": "string or null",
          "confidence": "low|medium|high"
        }
      ]
    }
  ],
  "tools": ["string"],
  "steps": [
    {
      "step_number": 1,
      "instruction": "clean beginner-friendly English instruction",
      "spoken": "original spoken text untouched",
      "start": 0.0,
      "end": 5.0,
      "cues": ["sensory cues"],
      "uncertainties": [
        {
          "term": "string",
          "interpretation": "string or null",
          "evidence": "string or null",
          "confidence": "low|medium|high"
        }
      ]
    }
  ],
  "notes": ["string"]
}

Rules:
- Extract EVERY cooking action sentence from the transcript into `steps` in chronological order.
  Do NOT skip steps just because ASR spelling is noisy (e.g. phonetic Hindi typos); write a clear
  English instruction while keeping Dadi's exact raw transcript line untouched in `spoken`.
- Extract EVERY ingredient and cooking tool mentioned anywhere in the transcript.
- NEVER invent gram/ml numbers for vague quantities.
- Flag every vague term (thoda, andaza, kuch, chutki, lagbhag, swad anusar, jitna chahiye)
  with an Uncertainty.
- Put greeting/hook sentences in `intro`, and closing CTA sentences in `notes`, not in `steps`.
- If visual events are empty or marked "local stub", set BOTH `evidence` and `interpretation`
  to null (do NOT put gram/ml numbers in `Uncertainty.interpretation` without visual evidence).
"""


def _resolve_api_key(settings: Settings) -> str:
    key = settings.gemini_api_key.strip() or os.environ.get("GOOGLE_API_KEY", "").strip()
    if not key:
        raise ConfigError(
            "GEMINI_API_KEY (or GOOGLE_API_KEY) must be set when AGENT_PROVIDER=gemini."
        )
    return key


def _build_user_prompt(segments: list[Segment], events: list[VisualEvent]) -> str:
    sentences = build_sentences(segments)
    lines = ["Transcript sentences:"]
    for idx, seg in enumerate(sentences):
        lines.append(f"[{idx}] {seg.start:.1f}-{seg.end:.1f}s: {seg.text}")
    if events:
        lines.append("\nVisual events:")
        for ev in events:
            lines.append(f"[{ev.timestamp:.1f}s] {ev.description} cues={ev.cues}")
    else:
        lines.append("\nVisual events: none (local mode)")
    return "\n".join(lines)


def _is_retryable_gemini(exc: BaseException) -> bool:
    return isinstance(exc, ProviderError) and exc.retryable


class GeminiAgentProvider:
    """Synthesize a validated Recipe via Google Gemini REST API."""

    name = "gemini"

    def __init__(self, settings: Settings, http_client: Any | None = None) -> None:
        self.settings = settings
        self._http_client = http_client

    @retry(
        stop=stop_after_attempt(4),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        retry=retry_if_exception(_is_retryable_gemini),
        reraise=True,
    )
    def _post_generate(self, api_key: str, prompt: str) -> tuple[str, int, int]:
        url = f"{GEMINI_API_BASE}/{self.settings.gemini_model}:generateContent"
        # Send key via HTTP header rather than query param so it never appears in logged URLs.
        headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
        payload = {
            "system_instruction": {"parts": [{"text": _SYSTEM_PROMPT}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.1,
                "maxOutputTokens": 4096,
                "responseMimeType": "application/json",
            },
        }
        try:
            if self._http_client is not None:
                resp = self._http_client.post(url, headers=headers, json=payload)
            else:
                with httpx.Client(timeout=REQUEST_TIMEOUT_S) as client:
                    resp = client.post(url, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            raise ProviderError(
                service="gemini",
                code=type(exc).__name__,
                retryable=True,
                message="Gemini HTTP request failed.",
            ) from exc

        if resp.status_code >= 400:
            raise ProviderError(
                service="gemini",
                code=f"HTTP_{resp.status_code}",
                retryable=resp.status_code == 429 or resp.status_code >= 500,
                message=f"Gemini API returned HTTP {resp.status_code}.",
            )

        body = resp.json()
        candidates = body.get("candidates") or []
        parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
        text = "".join(str(p.get("text", "")) for p in parts if isinstance(p, dict))
        usage = body.get("usageMetadata") or {}
        return (
            text,
            int(usage.get("promptTokenCount", 0)),
            int(usage.get("candidatesTokenCount", 0)),
        )

    def synthesize_recipe(
        self,
        segments: list[Segment],
        events: list[VisualEvent],
        job_id: str,
        providers: dict[str, str],
    ) -> Recipe:
        """Call Gemini with JSON mode, retry once on validation failure, and repair."""
        api_key = _resolve_api_key(self.settings)
        sentences = build_sentences(segments)
        prompt = _build_user_prompt(segments, events)
        min_expected_steps = max(3, len(sentences) // 4) if len(sentences) >= 6 else 1
        total_in = 0
        total_out = 0
        last_error: Exception | None = None

        with log_stage(
            logger,
            "agent",
            provider=self.name,
            model_id=self.settings.gemini_model,
        ) as meta:
            for attempt in range(1, MAX_JSON_ATTEMPTS + 1):
                raw_text, in_tok, out_tok = self._post_generate(api_key, prompt)
                total_in += in_tok
                total_out += out_tok
                try:
                    data = json.loads(raw_text)
                    draft = DraftRecipe.model_validate(data)
                    if attempt < MAX_JSON_ATTEMPTS and len(draft.steps) < min_expected_steps:
                        raise ValueError(
                            f"Only {len(draft.steps)} steps extracted from {len(sentences)} "
                            "sentences; include all cooking actions and ingredients."
                        )
                    draft.job_id = job_id
                    draft.providers = providers
                    recipe = repair_uncertainties(draft)
                    meta["input_tokens"] = total_in
                    meta["output_tokens"] = total_out
                    meta["uncertainties"] = recipe.uncertainty_count
                    meta["steps"] = len(recipe.steps)
                    return recipe
                except (json.JSONDecodeError, ValidationError, ValueError) as exc:
                    last_error = exc
                    logger.warning(
                        "gemini_structured_output_retry",
                        extra={"stage": "agent", "extra_data": {"attempt": attempt}},
                    )
                    prompt = (
                        f"{prompt}\n\nYour previous JSON was incomplete or invalid: {exc}. "
                        "Return ONLY valid JSON covering ALL cooking actions and ingredients."
                    )

        raise ProviderError(
            service="gemini",
            code="StructuredOutputInvalid",
            retryable=False,
            message=(
                f"Gemini output remained invalid after {MAX_JSON_ATTEMPTS} attempts: {last_error}"
            ),
        )
