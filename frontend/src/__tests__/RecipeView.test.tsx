import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { RecipeView } from "@/components/RecipeView";
import { StageStepper } from "@/components/StageStepper";
import { ToastProvider } from "@/components/ui/toast";
import recipeFixture from "@/test/fixtures/recipe.json";
import { adaptRecipe } from "@/api";

const recipe = adaptRecipe(recipeFixture);

describe("RecipeView and CookMode", () => {
  it("renders summary, toggles original words, and opens Cook Mode", () => {
    render(
      <ToastProvider>
        <RecipeView recipe={recipe} onReset={vi.fn()} />
      </ToastProvider>,
    );

    expect(screen.getByRole("heading", { name: recipe.name })).toBeInTheDocument();
    expect(
      screen.getByText(/estimates Dadi left to your judgement/i),
    ).toBeInTheDocument();

    // Toggle to Dadi's original words
    fireEvent.click(
      screen.getByRole("button", { name: /Show Dadi's original words/i }),
    );
    expect(
      screen.getByRole("button", { name: /Showing Dadi's words/i }),
    ).toBeInTheDocument();

    // Open Cook Mode and advance step
    fireEvent.click(screen.getByRole("button", { name: /Cook Mode/i }));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(screen.getByText(/Step 1 of/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Next step/i }));
    expect(screen.getByText(/Step 2 of/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Exit/i }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("opens UncertaintyBadge popover with evidence on click", () => {
    render(
      <ToastProvider>
        <RecipeView recipe={recipe} onReset={vi.fn()} />
      </ToastProvider>,
    );

    const triggers = screen.getAllByRole("button", {
      name: /Dadi's estimate:/i,
    });
    expect(triggers.length).toBeGreaterThan(0);
    fireEvent.click(triggers[0]!);
    expect(
      screen.getByText(/Possible interpretation \(not an exact measurement\)/i),
    ).toBeInTheDocument();
  });
});

describe("StageStepper", () => {
  it("displays failure message and retry action when job fails", () => {
    const onCancel = vi.fn();
    render(
      <StageStepper
        jobId="test123"
        stage="stt"
        status="failed"
        errorMessage="Audio track missing"
        onCancel={onCancel}
      />,
    );
    expect(screen.getByRole("alert")).toHaveTextContent("Audio track missing");
    fireEvent.click(
      screen.getByRole("button", { name: /Try another video/i }),
    );
    expect(onCancel).toHaveBeenCalledTimes(1);
  });
});
