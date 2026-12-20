"""Tests for Strands agent wrapper using a fake Strands agent."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from andaaz.agent_strands import (
    AgentContext,
    StrandsBedrockAgentProvider,
    merge_flagged_uncertainties,
)
from andaaz.config import Settings
from andaaz.schemas import DraftRecipe, Ingredient, RecipeStep, Segment, Uncertainty, VisualEvent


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


def test_merge_flagged_uncertainties_edge_cases() -> None:
    draft = DraftRecipe(
        name="Test",
        steps=[
            RecipeStep(
                step_number=1,
                instruction="Step 1",
                spoken="Thoda sa ghee daalo.",
                start=0.0,
                end=10.0,
                uncertainties=[Uncertainty(term="thoda", confidence="low")],
            ),
            RecipeStep(
                step_number=2,
                instruction="Step 2",
                spoken="Andaza se cheeni daalo.",
                start=10.0,
                end=20.0,
            ),
        ],
    )
    flagged = [
        # Duplicate term on step 1 -> should not duplicate
        (5.0, Uncertainty(term="thoda", confidence="medium")),
        # Boundary timestamp spanning step 1 & step 2 -> attaches to first matching (step 1)
        (10.0, Uncertainty(term="kuch", confidence="low")),
        # Timestamp overlapping neither step, but term matches step 2 spoken -> attaches to step 2
        (99.0, Uncertainty(term="andaza", confidence="medium", evidence="frame at 15s")),
    ]
    merged = merge_flagged_uncertainties(draft, flagged)
    step1_terms = [u.term for u in merged.steps[0].uncertainties]
    step2_terms = [u.term for u in merged.steps[1].uncertainties]
    assert step1_terms == ["thoda", "kuch"]
    assert "andaza" in step2_terms


def test_strands_structured_output_retries_on_validation_error() -> None:
    prompts_seen: list[str] = []

    def fake_agent_factory(ctx: AgentContext, tools: list[Any]):
        def run(prompt: str) -> _FakeAgentResult:
            prompts_seen.append(prompt)
            if len(prompts_seen) == 1:
                return _FakeAgentResult(
                    structured_output={"not_a_recipe": True},  # type: ignore[arg-type]
                    metrics=_FakeMetrics(accumulated_usage={"inputTokens": 50, "outputTokens": 10}),
                )
            return _FakeAgentResult(
                structured_output=DraftRecipe(
                    name="Retried Halwa",
                    ingredients=[Ingredient(item="Ghee", qty="thoda sa")],
                    steps=[
                        RecipeStep(
                            step_number=1,
                            instruction="Heat ghee.",
                            spoken="Thoda sa ghee daalo.",
                        )
                    ],
                ),
                metrics=_FakeMetrics(accumulated_usage={"inputTokens": 100, "outputTokens": 40}),
            )

        return run

    settings = Settings(
        andaaz_bucket="b",
        bedrock_llm_model_id="m1",
        bedrock_vision_model_id="m2",
    )
    recipe = StrandsBedrockAgentProvider(
        settings=settings,
        agent_factory=fake_agent_factory,
    ).synthesize_recipe(
        segments=[Segment(start=0.0, end=5.0, text="Thoda sa ghee daalo.")],
        events=[],
        job_id="retry01",
        providers={"stt": "local", "vision": "local", "agent": "strands"},
    )
    assert len(prompts_seen) == 2
    assert "failed validation" in prompts_seen[1]
    assert recipe.name == "Retried Halwa"
    assert recipe.ingredients[0].uncertainties[0].term == "thoda"


def test_strands_builds_gemini_model_when_llm_provider_is_gemini() -> None:
    from strands.models.gemini import GeminiModel

    settings = Settings(
        stt_provider="local",
        vision_provider="gemini",
        llm_provider="gemini",
        storage_provider="local",
        agent_provider="strands",
        gemini_api_key="FAKE-GEMINI-KEY",
        gemini_model="gemini-3.5-flash-lite",
    )
    from andaaz.agent_strands import _is_retryable_strands_exc

    provider = StrandsBedrockAgentProvider(settings=settings)
    model = provider._build_model()
    assert isinstance(model, GeminiModel)
    assert model.config["model_id"] == "gemini-3.5-flash-lite"
    assert model.client_args["http_options"]["timeout"] == 45_000
    assert _is_retryable_strands_exc(TimeoutError("Read timed out")) is True


def test_strands_three_stage_excludes_intro_and_keeps_all_actions() -> None:
    from andaaz.agent_stages import (
        ExtractionPlan,
        NormalizationPlan,
        NormalizedSentence,
        SegmentationPlan,
        StepRange,
    )

    segments = [
        Segment(start=0.0, end=5.0, text="Na toh gajar kaatne ka jhanjhat!"),
        Segment(start=17.0, end=25.0, text="Ek kilo gajar dho ke chheel lo."),
        Segment(start=30.0, end=38.0, text="Cooker mein gajar aur do gilas doodh daalo."),
        Segment(start=50.0, end=60.0, text="Ab andaza se 5 seeti lagao."),
    ]
    events = [
        VisualEvent(timestamp=20.0, description="Peeling red carrots", cues=["peeled carrots"]),
        VisualEvent(timestamp=34.0, description="Pouring milk", cues=["milk stream"]),
    ]
    seg_prompts: list[str] = []

    def fake_stage_factory(schema: type[Any], ctx: AgentContext, tools: list[Any]):
        def run(prompt: str) -> Any:
            if schema is NormalizationPlan:
                return _FakeAgentResult(
                    structured_output=NormalizationPlan(  # type: ignore[arg-type]
                        sentences=[
                            NormalizedSentence(index=i, spoken=s.text, normalized=s.text)
                            for i, s in enumerate(segments)
                        ]
                    ),
                    metrics=_FakeMetrics(accumulated_usage={"inputTokens": 50, "outputTokens": 20}),
                )
            if schema is SegmentationPlan:
                seg_prompts.append(prompt)
                if len(seg_prompts) == 1:
                    # First attempt skips index 2 (middle action) -> should trigger retry!
                    return _FakeAgentResult(
                        structured_output=SegmentationPlan(  # type: ignore[arg-type]
                            ranges=[
                                StepRange(start_idx=0, end_idx=0, kind="intro", instruction="Hook"),
                                StepRange(
                                    start_idx=1,
                                    end_idx=1,
                                    kind="action",
                                    instruction="Peel carrots.",
                                ),
                                StepRange(
                                    start_idx=3,
                                    end_idx=3,
                                    kind="action",
                                    instruction="Cook 5 whistles.",
                                ),
                            ]
                        ),
                        metrics=_FakeMetrics(
                            accumulated_usage={"inputTokens": 60, "outputTokens": 25}
                        ),
                    )
                return _FakeAgentResult(
                    structured_output=SegmentationPlan(  # type: ignore[arg-type]
                        ranges=[
                            StepRange(start_idx=0, end_idx=0, kind="intro", instruction="Hook"),
                            StepRange(
                                start_idx=1,
                                end_idx=1,
                                kind="action",
                                instruction="Wash and peel 1 kg carrots.",
                                cues=["peeled carrots"],
                            ),
                            StepRange(
                                start_idx=2,
                                end_idx=2,
                                kind="action",
                                instruction="Add carrots and 2 glasses milk to cooker.",
                                cues=["milk stream"],
                            ),
                            StepRange(
                                start_idx=3,
                                end_idx=3,
                                kind="action",
                                instruction="Pressure cook for 5 whistles.",
                            ),
                        ]
                    ),
                    metrics=_FakeMetrics(accumulated_usage={"inputTokens": 65, "outputTokens": 30}),
                )
            return _FakeAgentResult(
                structured_output=ExtractionPlan(  # type: ignore[arg-type]
                    name="Dadi's Gajar Halwa",
                    ingredients=[
                        Ingredient(
                            item="Carrots",
                            qty="ek kilo",
                            quantity_kind="exact",
                            quantity_text="Ek kilo",
                            source_span="Ek kilo gajar",
                        ),
                    ],
                    tools=["pressure cooker"],
                ),
                metrics=_FakeMetrics(accumulated_usage={"inputTokens": 40, "outputTokens": 20}),
            )

        return run

    settings = Settings(
        llm_provider="gemini",
        gemini_api_key="FAKE-GEMINI-KEY",
        gemini_model="gemini-3-flash-preview",
    )
    recipe = StrandsBedrockAgentProvider(
        settings=settings,
        stage_agent_factory=fake_stage_factory,
    ).synthesize_recipe(
        segments=segments,
        events=events,
        job_id="stage3_01",
        providers={"stt": "local", "vision": "gemini", "llm": "gemini", "agent": "strands"},
    )
    assert len(seg_prompts) == 2
    assert "Missing sentence indices" in seg_prompts[1]
    assert recipe.intro == ["Na toh gajar kaatne ka jhanjhat!"]
    assert len(recipe.steps) == 3
    assert recipe.steps[0].start == 17.0
    assert recipe.steps[1].start == 30.0
    assert recipe.steps[2].uncertainties[0].term == "andaza"


def test_strands_builds_groq_openai_model_when_llm_provider_is_groq() -> None:
    from strands.models.openai import OpenAIModel

    settings = Settings(
        stt_provider="local",
        vision_provider="gemini",
        llm_provider="groq",
        storage_provider="local",
        agent_provider="strands",
        groq_api_key="FAKE-GROQ-KEY",
        groq_model="llama-3.3-70b-versatile",
    )
    provider = StrandsBedrockAgentProvider(settings=settings)
    model = provider._build_model()
    assert isinstance(model, OpenAIModel)
    assert model.config["model_id"] == "llama-3.3-70b-versatile"
    assert model.client_args["base_url"] == "https://api.groq.com/openai/v1"
    assert model.client_args["timeout"] == 45.0


def test_strands_retries_on_groq_tool_call_schema_validation_error() -> None:
    calls: list[str] = []

    def fake_agent_factory(ctx: AgentContext, tools: list[Any]):
        del ctx, tools

        def run(prompt: str) -> _FakeAgentResult:
            calls.append(prompt)
            if len(calls) == 1:
                raise RuntimeError(
                    "Tool call validation failed: parameters for tool SegmentationPlan "
                    "did not match schema: missing properties: 'start_idx'"
                )
            return _FakeAgentResult(
                structured_output=DraftRecipe(
                    name="Recovered Groq Recipe",
                    steps=[
                        RecipeStep(
                            step_number=1,
                            instruction="Heat ghee.",
                            spoken="Ghee garam karo.",
                        )
                    ],
                ),
                metrics=_FakeMetrics(accumulated_usage={"inputTokens": 80, "outputTokens": 30}),
            )

        return run

    settings = Settings(
        llm_provider="groq",
        groq_api_key="FAKE-GROQ-KEY",
    )
    recipe = StrandsBedrockAgentProvider(
        settings=settings,
        agent_factory=fake_agent_factory,
    ).synthesize_recipe(
        segments=[Segment(start=0.0, end=5.0, text="Ghee garam karo.")],
        events=[],
        job_id="groq_retry01",
        providers={"stt": "local", "vision": "gemini", "llm": "groq", "agent": "strands"},
    )
    assert len(calls) == 2
    assert "failed schema/JSON validation" in calls[1]
    assert recipe.name == "Recovered Groq Recipe"


def test_groq_json_stage_agent_parses_json_mode_response() -> None:
    from types import SimpleNamespace

    from andaaz.agent_stages import SegmentationPlan
    from andaaz.agent_strands import _GroqJsonStageAgent

    class _FakeCompletions:
        def create(self, **kwargs: Any) -> Any:
            assert kwargs["response_format"] == {"type": "json_object"}
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(
                            content=(
                                '{"ranges": [{"start_idx": 0, "end_idx": 0, "kind": "action", '
                                '"instruction": "Heat ghee.", "cues": ["shimmer"]}], '
                                '"dropped_indices": []}'
                            )
                        )
                    )
                ],
                usage=SimpleNamespace(prompt_tokens=110, completion_tokens=35),
            )

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=_FakeCompletions()))
    agent = _GroqJsonStageAgent(
        api_key="FAKE",
        model_id="openai/gpt-oss-120b",
        schema=SegmentationPlan,
        system_prompt="Classify.",
        client=fake_client,
    )
    res = agent("Classify")
    assert res.structured_output.ranges[0].instruction == "Heat ghee."
    assert res.metrics.accumulated_usage == {"inputTokens": 110, "outputTokens": 35}
