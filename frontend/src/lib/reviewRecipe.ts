import type { Recipe } from "@/types";
import { adaptRecipe } from "@/api";

const key = (recipe: Recipe) => `andaaz.review.${recipe.job_id}.${recipe.generated_at}`;

export function loadReview(original: Recipe): Recipe {
  try {
    const raw = localStorage.getItem(key(original));
    if (raw) {
      const draft = adaptRecipe(JSON.parse(raw));
      if (draft.job_id === original.job_id && draft.generated_at === original.generated_at) {
        return draft;
      }
    }
  } catch { /* The original remains usable without browser storage. */ }
  return original;
}

export function saveReview(original: Recipe, draft: Recipe | null) {
  if (draft) localStorage.setItem(key(original), JSON.stringify(draft));
  else localStorage.removeItem(key(original));
}

const spokenNumbers = new Map<string, number>([
  ["एक", 1], ["दो", 2], ["तीन", 3], ["चार", 4], ["आधा", 0.5],
  ["ek", 1], ["do", 2], ["teen", 3], ["char", 4], ["aadha", 0.5],
]);

const units = /^(\d+(?:\.\d+)?|एक|दो|तीन|चार|आधा|ek|do|teen|char|aadha)\s*(kg|g|grams?|gm|ml|l|liters?|litres?|cups?|tsp|tbsp|किलो|ग्राम|कप|लीटर|चम्मच)$/iu;

export function scaledRecipe(base: Recipe, factor: number): Recipe {
  if (factor === 1) return base;
  let count = 0;
  const ingredients = base.ingredients.map(ing => {
    if (ing.quantity_kind !== "exact" || ing.uncertainties.length) return ing;
    const match = units.exec(ing.qty.trim());
    if (!match) return ing;
    const value = spokenNumbers.get(match[1]!.toLowerCase()) ?? Number(match[1]);
    const newAmount = value * factor;
    if (!Number.isFinite(newAmount) || newAmount < 0.001) return ing;
    count++;
    return { ...ing, qty: `${Number(newAmount.toFixed(3))} ${match[2]}`,
      note: [ing.note, `Original: ${ing.qty}`].filter(Boolean).join(" ") };
  });
  const servings = base.servings && /^\d+$/.test(base.servings)
    ? String(Number(base.servings) * factor) : `${factor}× batch`;
  return { ...base, ingredients, servings, notes: [
    `Scaled ${count} exact amounts by ${factor}×. Check all other amounts and original instructions before cooking.`,
    ...base.notes,
  ] };
}
