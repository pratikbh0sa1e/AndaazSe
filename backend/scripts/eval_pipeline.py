"""Evaluation harness comparing predicted Recipe JSON against a gold JSON (Part 10E)."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any  # Any: reads flexible gold evaluation JSON template

from pydantic import BaseModel

from andaaz.config import BACKEND_ROOT
from andaaz.schemas import Ingredient, Recipe, RecipeStep
from andaaz.utils.vague import find_vague_terms

_NUM_RE = re.compile(r"[\d\u0966-\u096F]+(?:\.[\d\u0966-\u096F]+)?")


class EvalMetrics(BaseModel):
    """Summary evaluation metrics saved to out/eval.md."""

    ingredient_precision: float
    ingredient_recall: float
    ingredient_f1: float
    quantity_exact_match: float
    vague_term_recall: float
    mean_step_boundary_error_s: float
    duplicate_timestamps: int
    invented_numbers: int
    utensil_cue_recall: float | None
    bounded_range_violations: int

    def to_markdown(self, recipe_path: Path, gold_path: Path) -> str:
        """Render evaluation metrics as a Markdown table."""
        recall = self.utensil_cue_recall if self.utensil_cue_recall is not None else "unscored"
        return "\n".join(
            [
                "# Andaaz Se — Evaluation Report",
                "",
                f"- **Recipe:** `{recipe_path}`",
                f"- **Gold:** `{gold_path}`",
                "",
                "| Metric | Value | Target |",
                "|---|---:|---|",
                f"| Ingredient Precision | {self.ingredient_precision:.2f} | higher better |",
                f"| Ingredient Recall | {self.ingredient_recall:.2f} | higher better |",
                f"| Ingredient F1 | {self.ingredient_f1:.2f} | higher better |",
                f"| Quantity Exact-Match | {self.quantity_exact_match:.2f} | higher better |",
                f"| Vague-Term Recall | {self.vague_term_recall:.2f} | higher better |",
                (
                    "| Mean Step-Boundary Error (s) | "
                    f"{self.mean_step_boundary_error_s:.2f} | lower better |"
                ),
                f"| Duplicate Timestamps | {self.duplicate_timestamps} | must be 0 |",
                f"| Utensil cue recall | {recall} | higher better |",
                f"| Bounded range violations | {self.bounded_range_violations} | must be 0 |",
                f"| Invented Numbers | {self.invented_numbers} | must be 0 |",
                "",
            ]
        )


def _norm_item(name: str) -> str:
    return name.lower().split("(", 1)[0].strip()


def _count_duplicate_timestamps(recipe: Recipe) -> int:
    seen: set[tuple[float, float]] = set()
    dups = 0
    for step in recipe.steps:
        if step.start is None or step.end is None:
            continue
        span = (step.start, step.end)
        if span in seen:
            dups += 1
        seen.add(span)
    return dups


def _count_invented_numbers(recipe: Recipe) -> int:
    spoken_nums = set(_NUM_RE.findall(" ".join(s.spoken for s in recipe.steps)))
    invented = 0
    for ing in recipe.ingredients:
        qty_nums = set(_NUM_RE.findall(ing.qty))
        invented += len(qty_nums - spoken_nums)
    return invented


def _compute_mean_boundary_error(recipe: Recipe, gold_steps: list[dict[str, Any]]) -> float:
    if not gold_steps or not recipe.steps:
        return 0.0
    errors: list[float] = []
    for g in gold_steps:
        g_start = float(g.get("start", 0.0))
        g_end = float(g.get("end", g_start))
        best = min(
            (
                (abs((s.start or 0.0) - g_start) + abs((s.end or 0.0) - g_end)) / 2.0
                for s in recipe.steps
                if s.start is not None and s.end is not None
            ),
            default=0.0,
        )
        errors.append(best)
    return round(sum(errors) / len(errors), 3) if errors else 0.0


def _cue_recall(recipe: Recipe, cues: list[dict[str, Any]]) -> float | None:
    """Score timestamped utensil evidence against annotated addition frames."""
    if not cues:
        return None
    evidence = [(u.evidence or "").lower() for step in recipe.steps for u in step.uncertainties]
    matches = sum(
        any(
            str(c["utensil"]).lower() in e and f"at {float(c['timestamp']):.1f}s" in e
            for e in evidence
        )
        for c in cues
    )
    return round(matches / len(cues), 3)


def _range_violations(recipe: Recipe) -> int:
    errors = 0
    items: list[Ingredient | RecipeStep] = [*recipe.steps, *recipe.ingredients]
    for item in items:
        for u in item.uncertainties:
            interpretation = u.interpretation or ""
            if u.confidence == "high":
                errors += 1
            elif interpretation and u.term in {"thoda", "andaza", "chutki", "swad anusar"}:
                bounded = re.search(r"[0-9⅛⅜⅝⅞]\s*[–-]\s*[0-9⅛⅜⅝⅞]", interpretation)
                anchored = u.confidence == "medium" and bool(u.evidence)
                prior = u.confidence == "low" and interpretation.startswith(
                    "Typical culinary range"
                )
                errors += int(not bounded or not (anchored or prior))
    return errors


def evaluate_recipe(recipe: Recipe, gold: dict[str, Any]) -> EvalMetrics:
    """Compute Part 10E evaluation metrics comparing a Recipe against gold annotations."""
    gold_ings = gold.get("ingredients", [])
    gold_names = {_norm_item(str(g.get("item", ""))) for g in gold_ings if g.get("item")}
    pred_map = {_norm_item(i.item): i for i in recipe.ingredients}
    pred_names = set(pred_map.keys())

    tp = len(gold_names & pred_names)
    precision = tp / len(pred_names) if pred_names else 0.0
    recall = tp / len(gold_names) if gold_names else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0

    qty_hits = 0
    for g in gold_ings:
        key = _norm_item(str(g.get("item", "")))
        pred = pred_map.get(key)
        if pred and pred.qty.lower().strip() == str(g.get("qty", "")).lower().strip():
            qty_hits += 1
    qty_match = qty_hits / len(gold_ings) if gold_ings else 0.0

    gold_vague = {str(t).lower() for t in gold.get("vague_terms", [])}
    pred_vague = {
        term.lower()
        for step in recipe.steps
        for unc in step.uncertainties
        for term in (find_vague_terms(unc.term) or [unc.term])
    } | {
        term.lower()
        for ing in recipe.ingredients
        for unc in ing.uncertainties
        for term in (find_vague_terms(unc.term) or [unc.term])
    }
    vague_recall = len(gold_vague & pred_vague) / len(gold_vague) if gold_vague else 1.0

    return EvalMetrics(
        ingredient_precision=round(precision, 3),
        ingredient_recall=round(recall, 3),
        ingredient_f1=round(f1, 3),
        quantity_exact_match=round(qty_match, 3),
        vague_term_recall=round(vague_recall, 3),
        mean_step_boundary_error_s=_compute_mean_boundary_error(recipe, gold.get("steps", [])),
        duplicate_timestamps=_count_duplicate_timestamps(recipe),
        invented_numbers=_count_invented_numbers(recipe),
        utensil_cue_recall=_cue_recall(recipe, gold.get("utensil_cues", [])),
        bounded_range_violations=_range_violations(recipe),
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments for andaaz-eval."""
    parser = argparse.ArgumentParser(description="Evaluate Recipe JSON against gold JSON.")
    parser.add_argument(
        "--recipe",
        type=Path,
        default=BACKEND_ROOT / "out" / "sample60-v2" / "recipe.json",
    )
    parser.add_argument(
        "--gold",
        type=Path,
        default=None,
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=BACKEND_ROOT / "out" / "eval.md",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run evaluation and write Markdown report to out/eval.md."""
    args = parse_args(argv)
    gold_path = args.gold
    if gold_path is None:
        preferred = BACKEND_ROOT / "eval" / "gold" / "sample60.json"
        gold_path = (
            preferred
            if preferred.exists()
            else BACKEND_ROOT / "eval" / "gold" / "sample60.template.json"
        )
    recipe = Recipe.model_validate_json(args.recipe.read_text(encoding="utf-8"))
    gold = json.loads(gold_path.read_text(encoding="utf-8"))
    metrics = evaluate_recipe(recipe, gold)
    md = metrics.to_markdown(args.recipe, gold_path)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
