import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, afterEach, describe, expect, it, vi } from "vitest";
import { RecipeView } from "@/components/RecipeView";
import { ToastProvider } from "@/components/ui/toast";
import recipeFixture from "@/test/fixtures/recipe.json";
import { adaptRecipe } from "@/api";
import { loadReview, scaledRecipe } from "@/lib/reviewRecipe";

const recipe = adaptRecipe(recipeFixture);

beforeEach(() => {
  const store = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => store.get(key) ?? null,
    setItem: (key: string, value: string) => store.set(key, value),
    removeItem: (key: string) => store.delete(key),
  });
});
afterEach(() => vi.unstubAllGlobals());

describe("review workflow", () => {
  it("edits a browser copy and restores the unmodified recipe", () => {
    render(<ToastProvider><RecipeView recipe={recipe} onReset={vi.fn()} /></ToastProvider>);
    fireEvent.click(screen.getByText("Review & edit"));
    fireEvent.change(screen.getByLabelText("Recipe name"), { target: { value: "Sunday halwa" } });
    fireEvent.change(screen.getByLabelText("Quantity 1"), { target: { value: "1 kg" } });
    fireEvent.click(screen.getByText("Save changes"));
    expect(screen.getByRole("heading", { name: "Sunday halwa" })).toBeInTheDocument();
    expect(loadReview(recipe).ingredients[0]?.qty).toBe("1 kg");
    expect(loadReview(recipe).ingredients[0]?.quantity_text).toBeNull();
    fireEvent.click(screen.getByText("Restore original"));
    expect(loadReview(recipe)).toBe(recipe);
    expect(screen.getByRole("heading", { name: recipe.name })).toBeInTheDocument();
  });

  it("keeps the full recipe in the PDF view when filtering steps", () => {
    const { container } = render(<ToastProvider><RecipeView recipe={recipe} onReset={vi.fn()} /></ToastProvider>);
    fireEvent.click(screen.getByRole("tab", { name: /Dadi's estimates/ }));
    const printed = container.querySelector(".print-recipe");
    expect(printed?.querySelectorAll("section")).toHaveLength(recipe.ingredients.length + recipe.steps.length);
    expect(printed).toHaveTextContent(recipe.name);
  });

  it("seeks to the original source", () => {
    render(<ToastProvider><RecipeView recipe={recipe} onReset={vi.fn()} /></ToastProvider>);
    fireEvent.click(screen.getAllByRole("button", { name: /Watch step/ })[0]!);
    const video = document.querySelector("video")!;
    expect(video.getAttribute("src")).toBe(`/api/jobs/${recipe.job_id}/source`);
    Object.defineProperty(video, "duration", { value: 600 });
    fireEvent.loadedMetadata(video);
    expect(video.currentTime).toBe(recipe.steps[0]?.start);
  });

  it("scales only exact unambiguous amounts, preserving source text", () => {
    const exact = { ...recipe.ingredients[0]!, qty: "1.5 kg", quantity_kind: "exact" as const,
      quantity_text: "1.5 kg", uncertainties: [] };
    const batch = scaledRecipe({ ...recipe, ingredients: [exact, ...recipe.ingredients] }, 2);
    expect(batch.ingredients[0]?.qty).toBe("3 kg");
    expect(batch.ingredients[0]?.quantity_text).toBe("1.5 kg");
    expect(batch.ingredients[1]?.qty).toBe(recipe.ingredients[0]?.qty);
    expect(exact.qty).toBe("1.5 kg");
    const hindi = scaledRecipe({ ...recipe, ingredients: [{ ...exact, qty: "एक किलो" }] }, 2);
    expect(hindi.ingredients[0]?.qty).toBe("2 किलो");
  });
});
