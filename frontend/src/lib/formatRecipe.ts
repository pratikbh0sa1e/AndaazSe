import type { Recipe } from "@/types";

export function formatSeconds(sec: number): string {
  const mins = Math.floor(sec / 60);
  const rem = Math.floor(sec % 60);
  return `${mins}:${rem.toString().padStart(2, "0")}`;
}

export function formatTimeRange(
  start: number | null,
  end: number | null,
): string | null {
  if (start === null && end === null) return null;
  const s = start !== null ? formatSeconds(start) : "?";
  const e = end !== null ? formatSeconds(end) : "?";
  return `${s} – ${e}`;
}

export function recipeToPlainText(recipe: Recipe): string {
  const lines: string[] = [recipe.name];
  if (recipe.servings) lines.push(`Servings: ${recipe.servings}`);
  lines.push("", "INGREDIENTS (Dadi's original quantities preserved):");
  for (const ing of recipe.ingredients) {
    const flag = ing.uncertainties.some(u => u.term === "unclear ingredient")
      ? " [Check transcript]"
      : ing.uncertainties.length > 0 ? " [Dadi's estimate]" : "";
    const note = ing.note ? ` (${ing.note})` : "";
    lines.push(`- ${ing.item}: ${ing.qty}${note}${flag}`);
  }
  if (recipe.tools.length > 0) {
    lines.push("", `TOOLS: ${recipe.tools.join(", ")}`);
  }
  lines.push("", "STEPS:");
  for (const step of recipe.steps) {
    const time = formatTimeRange(step.start, step.end);
    lines.push(`${step.step_number}. ${step.instruction}${time ? ` [${time}]` : ""}`);
    if (step.cues.length > 0) {
      lines.push(`   Sensory cues: ${step.cues.join("; ")}`);
    }
    if (step.spoken) {
      lines.push(`   Dadi said: "${step.spoken}"`);
    }
  }
  if (recipe.notes.length > 0) {
    lines.push("", "NOTES:", ...recipe.notes.map((n) => `- ${n}`));
  }
  lines.push("", `Job ID: ${recipe.job_id}`);
  return lines.join("\n");
}
