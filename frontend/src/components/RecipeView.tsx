import type { Recipe } from "../types";
import { Footer } from "./Footer";
import { IngredientList } from "./IngredientList";
import { ProvidersBanner } from "./ProvidersBanner";
import { StepCard } from "./StepCard";

interface RecipeViewProps {
  recipe: Recipe;
  onReset: () => void;
}

export function RecipeView({ recipe, onReset }: RecipeViewProps) {
  return (
    <section aria-label="Generated recipe">
      <ProvidersBanner providers={recipe.providers} />

      <div className="title-bar">
        <div>
          <h1>{recipe.name}</h1>
          <p className="subtitle">Servings: {recipe.servings ?? "As prepared by Dadi"}</p>
        </div>
        <button type="button" className="btn btn-secondary" onClick={onReset}>
          Try another video
        </button>
      </div>

      <div className="grid">
        <IngredientList
          ingredients={recipe.ingredients}
          tools={recipe.tools}
          notes={recipe.notes}
        />

        <main className="card">
          <h2>Steps</h2>
          {recipe.steps.map((step) => {
            const firstEvidence = step.uncertainties.find((u) => u.evidence)?.evidence ?? undefined;
            return <StepCard key={step.step_number} step={step} visualNote={firstEvidence} />;
          })}
        </main>
      </div>

      <Footer jobId={recipe.job_id} generatedAt={recipe.generated_at} />
    </section>
  );
}
