"""Deterministic local recipe synthesizer (offline/fallback)."""

from __future__ import annotations

from andaaz.logging_conf import get_logger, log_stage
from andaaz.schemas import (
    DraftRecipe,
    Ingredient,
    Recipe,
    RecipeStep,
    Segment,
    Uncertainty,
    VisualEvent,
    repair_uncertainties,
)
from andaaz.utils.vague import find_vague_terms

logger = get_logger("providers.agent_local")


class LocalAgentProvider:
    """Deterministic offline recipe builder that preserves vague quantities."""

    name = "local"

    def synthesize_recipe(
        self,
        segments: list[Segment],
        events: list[VisualEvent],
        job_id: str,
        providers: dict[str, str],
    ) -> Recipe:
        """Build a DraftRecipe from segments and visual events, then auto-repair."""
        with log_stage(logger, "agent", provider=self.name) as meta:
            steps: list[RecipeStep] = []
            for idx, seg in enumerate(segments, start=1):
                nearest_ev = min(
                    events,
                    key=lambda ev: abs(ev.timestamp - seg.start),
                    default=None,
                )
                cues = list(nearest_ev.cues) if nearest_ev else []
                vague = find_vague_terms(seg.text)
                uncertainties = [
                    Uncertainty(
                        term=term,
                        interpretation=None,
                        evidence=(f"frame at {nearest_ev.timestamp:.1f}s" if nearest_ev else None),
                        confidence="low",
                    )
                    for term in vague
                ]
                steps.append(
                    RecipeStep(
                        step_number=idx,
                        instruction=seg.text,
                        spoken=seg.text,
                        start=seg.start,
                        end=seg.end,
                        cues=cues,
                        uncertainties=uncertainties,
                    )
                )

            draft = DraftRecipe(
                name="Dadi's Home Recipe (Offline Draft)",
                servings="As made in video",
                ingredients=[
                    Ingredient(item="Key ingredients per video", qty="andaza se"),
                ],
                tools=["kadhai"],
                steps=steps,
                notes=["Generated with local fallback agent; vague quantities preserved."],
                providers=providers,
                job_id=job_id,
            )
            recipe = repair_uncertainties(draft)
            meta["steps"] = len(recipe.steps)
            return recipe
