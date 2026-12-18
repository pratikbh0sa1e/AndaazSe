"""Tests for Strands agent wrapper using a fake Strands agent."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from andaaz.agent_strands import AgentContext, StrandsBedrockAgentProvider
from andaaz.config import Settings
from andaaz.schemas import DraftRecipe, Ingredient, RecipeStep, Segment, VisualEvent


@dataclass
class _FakeMetrics:
    accumulated_usage: dict[str, int]


@dataclass
class _FakeAgentResult:
    structured_output: DraftRecipe
    metrics: _FakeMetrics


def test_strands_agent_wrapper_calls_tools_merges_and_repairs() -> None:
    segments = [
        Segment(start=0.0, end=8.0, text="Kadhai mein thoda sa ghee daal do."),
        Segment(start=8.5, end=16.0, text="Ab andaza se cheeni daalo jab tak laal na ho."),
    ]
    events = [
        VisualEvent(timestamp=4.0, description="Pouring ~2 tbsp ghee", cues=["ghee shimmers"]),
        VisualEvent(timestamp=12.0, description="Adding sugar", cues=["deep red color"]),
    ]

    def fake_agent_factory(ctx: AgentContext, tools: list[Any]):
        get_transcript, get_visual, flag_uncertainty = tools

        def run(prompt: str) -> _FakeAgentResult:
            t_res = get_transcript(0.0, 20.0)
            v_res = get_visual(0.0, 20.0)
            assert len(t_res) == 2
            assert len(v_res) == 2
            flag_uncertainty(
                term="thoda",
                interpretation="roughly 2 tablespoons, per frame at 00:04",
                evidence="frame at 4.0s",
                confidence="medium",
                timestamp=4.0,
            )
            # Intentionally omit uncertainty on 'andaza' to verify repair_uncertainties runs!
            draft = DraftRecipe(
                name="Dadi's Gajar Ka Halwa",
                servings="4",
                ingredients=[
                    Ingredient(item="Ghee", qty="thoda sa"),
                    Ingredient(item="Sugar", qty="andaza se"),
                ],
                tools=["kadhai"],
                steps=[
                    RecipeStep(
                        step_number=1,
                        instruction="Heat ghee in the kadhai.",
                        spoken=segments[0].text,
                        start=0.0,
                        end=8.0,
                        cues=["ghee shimmers"],
                    ),
                    RecipeStep(
                        step_number=2,
                        instruction="Add sugar and cook until deep red.",
                        spoken=segments[1].text,
                        start=8.5,
                        end=16.0,
                        cues=["deep red color"],
                    ),
                ],
            )
            return _FakeAgentResult(
                structured_output=draft,
                metrics=_FakeMetrics(accumulated_usage={"inputTokens": 500, "outputTokens": 200}),
            )

        return run

    settings = Settings(
        andaaz_bucket="b",
        bedrock_llm_model_id="m1",
        bedrock_vision_model_id="m2",
    )
    provider = StrandsBedrockAgentProvider(settings=settings, agent_factory=fake_agent_factory)
    recipe = provider.synthesize_recipe(
        segments=segments,
        events=events,
        job_id="strands01",
        providers={"stt": "aws", "vision": "aws", "llm": "bedrock", "storage": "s3"},
    )

    assert recipe.job_id == "strands01"
    assert recipe.steps[0].uncertainties[0].term == "thoda"
    assert recipe.steps[0].uncertainties[0].confidence == "medium"
    assert recipe.steps[1].uncertainties[0].term == "andaza"
    assert recipe.steps[1].uncertainties[0].confidence == "low"
    assert recipe.ingredients[0].uncertainties[0].term == "thoda"
    assert recipe.ingredients[1].uncertainties[0].term == "andaza"
