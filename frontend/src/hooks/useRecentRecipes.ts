import { useCallback, useState } from "react";
import type { RecentRecipeEntry, Recipe } from "@/types";

const STORAGE_KEY = "andaaz-recent-recipes";
const MAX_RECENT = 6;

function loadRecent(): RecentRecipeEntry[] {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw) as unknown;
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(
      (item): item is RecentRecipeEntry =>
        typeof item === "object" &&
        item !== null &&
        typeof (item as RecentRecipeEntry).job_id === "string" &&
        typeof (item as RecentRecipeEntry).name === "string",
    );
  } catch {
    return [];
  }
}

function saveRecent(items: RecentRecipeEntry[]): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(items));
  } catch {
    // Ignore storage quota or private browsing errors
  }
}

export function countUncertainties(recipe: Recipe): number {
  const ingCount = recipe.ingredients.reduce(
    (sum, ing) => sum + ing.uncertainties.length,
    0,
  );
  const stepCount = recipe.steps.reduce(
    (sum, step) => sum + step.uncertainties.length,
    0,
  );
  return ingCount + stepCount;
}

export function useRecentRecipes() {
  const [recent, setRecent] = useState<RecentRecipeEntry[]>(loadRecent);

  const addRecent = useCallback((recipe: Recipe) => {
    const entry: RecentRecipeEntry = {
      job_id: recipe.job_id,
      name: recipe.name,
      generated_at: recipe.generated_at,
      providers: recipe.providers,
      uncertaintyCount: countUncertainties(recipe),
      stepCount: recipe.steps.length,
    };
    setRecent((prev) => {
      const filtered = prev.filter((item) => item.job_id !== recipe.job_id);
      const next = [entry, ...filtered].slice(0, MAX_RECENT);
      saveRecent(next);
      return next;
    });
  }, []);

  const clearRecent = useCallback(() => {
    setRecent([]);
    saveRecent([]);
  }, []);

  return { recent, addRecent, clearRecent };
}
