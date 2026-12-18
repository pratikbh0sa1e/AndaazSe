"""Self-contained HTML renderer for Andaaz Se recipes."""

from __future__ import annotations

import html
from pathlib import Path

from andaaz.schemas import Recipe, Uncertainty


def _badge_html(unc: Uncertainty) -> str:
    term = html.escape(unc.term)
    conf = html.escape(unc.confidence)
    parts = [f"confidence: {conf}"]
    if unc.interpretation:
        parts.append(f"est: {html.escape(unc.interpretation)}")
    if unc.evidence:
        parts.append(f"evidence: {html.escape(unc.evidence)}")
    detail = " | ".join(parts)
    return (
        f'<span class="badge badge-{conf}" title="{detail}">'
        f"~ {term} <small>({conf})</small></span>"
        + (f'<span class="unc-note">{detail}</span>' if unc.interpretation or unc.evidence else "")
    )


def render_recipe_html(recipe: Recipe) -> str:
    """Render a self-contained HTML page with uncertainty badges and providers banner."""
    provider_pills = "".join(
        f'<span class="prov-pill"><strong>{html.escape(k)}:</strong> {html.escape(v)}</span>'
        for k, v in recipe.providers.items()
    )
    local_vision_banner = (
        '<div class="local-notice">no visual analysis (local mode)</div>'
        if recipe.providers.get("vision") == "local"
        else ""
    )

    ing_rows = []
    for ing in recipe.ingredients:
        badges = "".join(_badge_html(u) for u in ing.uncertainties)
        note = f'<div class="muted">{html.escape(ing.note)}</div>' if ing.note else ""
        ing_rows.append(
            f"<li><strong>{html.escape(ing.item)}</strong>: "
            f'<span class="qty">{html.escape(ing.qty)}</span> {badges}{note}</li>'
        )

    step_cards = []
    for step in recipe.steps:
        ts_label = ""
        if step.start is not None:
            end_part = f" - {step.end:.1f}s" if step.end is not None else ""
            ts_label = f'<span class="ts">{step.start:.1f}s{end_part}</span>'
        spoken_html = (
            '<details class="spoken-wrap">'
            "<summary>Original speech (Dadi)</summary>"
            f'<blockquote class="spoken">&ldquo;{html.escape(step.spoken)}&rdquo;</blockquote>'
            "</details>"
            if step.spoken
            else ""
        )
        cues_html = "".join(f'<span class="cue">{html.escape(c)}</span>' for c in step.cues)
        badges_html = "".join(_badge_html(u) for u in step.uncertainties)
        step_cards.append(
            f"""<div class="step">
  <div class="step-head"><span class="step-num">Step {step.step_number}</span>{ts_label}</div>
  <p class="instruction">{html.escape(step.instruction)}</p>
  {spoken_html}
  <div class="meta-row">{cues_html}{badges_html}</div>
</div>"""
        )

    tools_html = ", ".join(html.escape(t) for t in recipe.tools) or "Standard kitchen tools"
    notes_html = "".join(f"<li>{html.escape(n)}</li>" for n in recipe.notes)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{html.escape(recipe.name)} — Andaaz Se</title>
<style>
  :root {{
    --bg: #fdf8f2; --card: #ffffff; --ink: #2a211c; --muted: #6e5f56;
    --accent: #b84a27; --border: #eadfd4;
    --low-bg: #fff1e6; --low-fg: #9a3412;
    --med-bg: #fef9c3; --med-fg: #854d0e;
    --high-bg: #dcfce7; --high-fg: #166534;
  }}
  body {{
    font-family: Georgia, "Segoe UI", serif; background: var(--bg); color: var(--ink);
    margin: 0; padding: 2rem 1rem; line-height: 1.55;
  }}
  .wrap {{ max-width: 860px; margin: 0 auto; }}
  .banner {{
    background: #2a211c; color: #fdf8f2; padding: 0.75rem 1rem; border-radius: 10px;
    display: flex; flex-wrap: wrap; gap: 0.5rem; align-items: center; margin-bottom: 1.5rem;
    font-family: system-ui, sans-serif; font-size: 0.85rem;
  }}
  .local-notice {{
    background: #fef3c7; color: #92400e; border: 1px solid #fcd34d;
    padding: 0.5rem 0.9rem; border-radius: 8px; margin-bottom: 1rem;
    font-family: system-ui, sans-serif; font-size: 0.88rem; font-weight: 600;
  }}
  .spoken-wrap {{ margin: 0.45rem 0; font-family: system-ui, sans-serif; font-size: 0.85rem; }}
  .spoken-wrap summary {{ cursor: pointer; color: var(--muted); }}
  .prov-pill {{
    background: rgba(255,255,255,0.12); padding: 0.2rem 0.55rem; border-radius: 999px;
  }}
  header {{ margin-bottom: 1.5rem; border-bottom: 2px solid var(--border); padding-bottom: 1rem; }}
  h1 {{ margin: 0 0 0.25rem 0; color: var(--accent); font-size: 2rem; }}
  .sub {{ color: var(--muted); font-family: system-ui, sans-serif; font-size: 0.9rem; }}
  .grid {{ display: grid; grid-template-columns: 1fr; gap: 1.25rem; }}
  @media (min-width: 720px) {{ .grid {{ grid-template-columns: 300px 1fr; }} }}
  .card {{
    background: var(--card); border: 1px solid var(--border); border-radius: 12px;
    padding: 1.15rem 1.25rem; box-shadow: 0 2px 8px rgba(42,33,28,0.04);
  }}
  h2 {{ margin-top: 0; font-size: 1.15rem; color: var(--accent); }}
  ul {{ padding-left: 1.2rem; margin: 0; }}
  li {{ margin-bottom: 0.65rem; }}
  .qty {{ font-weight: 600; background: #f6efe7; padding: 0.1rem 0.4rem; border-radius: 5px; }}
  .badge {{
    display: inline-block; font-family: system-ui, sans-serif; font-size: 0.78rem;
    padding: 0.15rem 0.5rem; border-radius: 999px; margin-left: 0.35rem; font-weight: 600;
  }}
  .badge-low {{ background: var(--low-bg); color: var(--low-fg); border: 1px solid #fdba74; }}
  .badge-medium {{ background: var(--med-bg); color: var(--med-fg); border: 1px solid #fde047; }}
  .badge-high {{ background: var(--high-bg); color: var(--high-fg); border: 1px solid #86efac; }}
  .unc-note {{
    display: block; font-family: system-ui, sans-serif; font-size: 0.78rem; color: var(--muted);
    margin-top: 0.2rem;
  }}
  .step {{ border-bottom: 1px solid var(--border); padding: 0.9rem 0; }}
  .step:last-child {{ border-bottom: none; }}
  .step-head {{ display: flex; justify-content: space-between; align-items: center; }}
  .step-num {{ font-weight: 700; color: var(--accent); font-family: system-ui, sans-serif; }}
  .ts {{ font-family: ui-monospace, monospace; font-size: 0.8rem; color: var(--muted); }}
  .spoken {{
    margin: 0.4rem 0; padding: 0.45rem 0.75rem; background: #faf3eb;
    border-left: 3px solid var(--accent); font-style: italic; color: #4a3b33;
  }}
  .meta-row {{
    display: flex; flex-wrap: wrap; gap: 0.4rem; align-items: center; margin-top: 0.4rem;
  }}
  .cue {{
    background: #eef2ff; color: #3730a3; font-family: system-ui, sans-serif;
    font-size: 0.78rem; padding: 0.15rem 0.5rem; border-radius: 6px;
  }}
  .muted {{ color: var(--muted); font-size: 0.85rem; }}
</style>
</head>
<body>
<div class="wrap">
  <div class="banner"><strong>Providers:</strong> {provider_pills}</div>
  {local_vision_banner}
  <header>
    <h1>{html.escape(recipe.name)}</h1>
    <div class="sub">
      Servings: {html.escape(recipe.servings or "Unspecified")} &middot;
      Job: <code>{html.escape(recipe.job_id)}</code> &middot;
      Generated: {html.escape(recipe.generated_at.isoformat())}
    </div>
  </header>
  <div class="grid">
    <aside class="card">
      <h2>Ingredients</h2>
      <ul>{"".join(ing_rows)}</ul>
      <h2 style="margin-top:1.25rem;">Tools</h2>
      <p class="muted">{tools_html}</p>
      {"<h2>Notes</h2><ul>" + notes_html + "</ul>" if notes_html else ""}
    </aside>
    <main class="card">
      <h2>Steps</h2>
      {"".join(step_cards)}
    </main>
  </div>
</div>
</body>
</html>
"""


def write_recipe_html(recipe: Recipe, path: Path) -> Path:
    """Render and write recipe.html to disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_recipe_html(recipe), encoding="utf-8")
    return path
