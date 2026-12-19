"""Tests for local rule-based agent, honest local vision stub, and HTML rendering."""

from __future__ import annotations

from pathlib import Path

from andaaz.providers.agent_local import LocalAgentProvider
from andaaz.providers.vision_local import LocalVisionProvider
from andaaz.render import render_recipe_html
from andaaz.schemas import Segment


def test_local_agent_extracts_cues_ingredients_and_preserves_vagueness() -> None:
    segments = [
        Segment(start=0.0, end=3.0, text="Kadhai mein thoda sa ghee daal do."),
        Segment(
            start=3.4,
            end=6.5,
            text="Phir 1 kg gajar daal ke bhuno jab tak gajar gehre laal na ho jaye.",
        ),
        Segment(start=8.2, end=11.0, text="Ab andaza se cheeni aur chutki bhar elaichi daalo."),
    ]
    vision = LocalVisionProvider()
    v_res = vision.analyze_frames([], job_id="local01")
    assert vision.confidence == 0.0
    assert v_res.events == []

    agent = LocalAgentProvider()
    recipe = agent.synthesize_recipe(
        segments=segments,
        events=v_res.events,
        job_id="local01",
        providers={
            "stt": "local",
            "vision": "local",
            "llm": "local",
            "storage": "local",
            "agent": "local",
        },
    )

    assert len(recipe.steps) >= 3
    assert "kadhai" in recipe.tools
    ing_map = {i.item.lower(): i for i in recipe.ingredients}
    assert ing_map["ghee"].qty == "thoda sa"
    assert ing_map["ghee"].uncertainties[0].term == "thoda"
    assert ing_map["gajar (carrots)"].qty == "1 kg"
    assert ing_map["cheeni (sugar)"].qty == "andaza se"
    assert ing_map["elaichi (cardamom)"].qty == "chutki bhar"

    all_cues = [c for s in recipe.steps for c in s.cues]
    assert any("gehre laal" in c.lower() for c in all_cues)
    assert all(u.evidence is None for s in recipe.steps for u in s.uncertainties)

    html = render_recipe_html(recipe)
    assert "no visual analysis (local mode)" in html
    assert "<details" in html
    assert "badge-low" in html


def test_local_agent_devanagari_clean_and_fuzzy_evidence() -> None:
    segments = [
        Segment(start=17.3, end=29.1, text="एक किलो लाल लाल गाजर लेकर पीलर की मदद से छिलके हटा लो।"),
        Segment(start=42.5, end=59.5, text="कुकर का ढक्कन लगाकर पका लो, गाजर सॉफ्ट हो जाती है।"),
        Segment(start=59.5, end=73.1, text="मैशर से मैश करके पकाए जब तक की दूध सूखने ना लग जाए।"),
        Segment(start=73.1, end=87.1, text="पनीर को मिक्सी के जार में दरदरा पीस लो।"),
        Segment(start=103.1, end=117.1, text="इसमें थोड़े से काजू, बादाम और किशमिश और लगबग चीनी डाल दो।"),
    ]
    recipe = LocalAgentProvider().synthesize_recipe(
        segments=segments,
        events=[],
        job_id="reg01",
        providers={"stt": "local", "vision": "local", "agent": "local"},
    )
    ing_map = {i.item: i for i in recipe.ingredients}
    assert "Gajar (carrots)" in ing_map
    assert "Doodh (milk)" in ing_map
    assert "Paneer" in ing_map
    assert ing_map["Kaju (cashews)"].qty == "थोड़े से"
    assert ing_map["Cheeni (sugar)"].qty == "लगबग"
    assert ing_map["Cheeni (sugar)"].uncertainties[0].evidence == "transcript may be garbled"
    assert "pressure cooker" in recipe.tools
    assert "peeler" in recipe.tools
    assert "masher" in recipe.tools
    assert "mixer jar" in recipe.tools
    cues = [c for s in recipe.steps for c in s.cues]
    assert any("जब तक" in c for c in cues)
    assert any("दरदरा" in c for c in cues)
    assert any(
        u.evidence == "transcript may be garbled" for s in recipe.steps for u in s.uncertainties
    )


def test_sentence_kinds_filter_intro_and_aside_from_steps() -> None:
    segments = [
        Segment(start=0.0, end=3.0, text="Welcome back to Dadi's kitchen!"),
        Segment(start=3.5, end=7.0, text="Kadhai mein thoda sa ghee daalo."),
        Segment(start=7.5, end=10.0, text="Please comment and subscribe for more!"),
    ]
    recipe = LocalAgentProvider().synthesize_recipe(
        segments=segments,
        events=[],
        job_id="kind01",
        providers={"stt": "local", "vision": "local", "agent": "local"},
    )
    assert len(recipe.steps) == 1
    assert "ghee" in recipe.steps[0].spoken.lower()
    assert recipe.intro == ["Welcome back to Dadi's kitchen!"]


def test_local_vision_stub_reports_zero_confidence(tmp_path: Path) -> None:
    frame = tmp_path / "f1.jpg"
    frame.write_bytes(b"JPG")
    vision = LocalVisionProvider()
    res = vision.analyze_frames([(0.0, frame)], job_id="local02")
    assert len(res.events) == 1
    assert res.events[0].cues == []
    assert "confidence=0.0" in res.events[0].description
