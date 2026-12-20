import { formatTimeRange } from "@/lib/formatRecipe";
import type { Recipe, Uncertainty } from "@/types";

function Evidence({ items }: { items: Uncertainty[] }) {
  return items.map((u, i) => (
    <p className="print-note" key={i}>
      {u.term} · {u.confidence} confidence
      {u.interpretation && ` · ${u.interpretation}`}
      {u.evidence && ` · ${u.evidence}`}
    </p>
  ));
}

/** Always export all steps, independent of filters, expanded quotes and popovers. */
export function PrintRecipe({ recipe }: { recipe: Recipe }) {
  return (
    <article className="print-recipe" aria-hidden="true">
      <header>ANDAAZ SE &nbsp; / &nbsp; {recipe.servings || "Home recipe"}</header>
      <h1>{recipe.name}</h1>
      {recipe.notes.map((note, i) => <p key={i} className="print-note">{note}</p>)}
      <h2>Ingredients</h2>
      {recipe.ingredients.map((item, i) => (
        <section key={i}>
          <strong>{item.item}</strong> · {item.qty}
          {item.note && <p>{item.note}</p>}
          <Evidence items={item.uncertainties} />
        </section>
      ))}
      {recipe.tools.length > 0 && <p>Tools · {recipe.tools.join(", ")}</p>}
      <h2>Method</h2>
      {recipe.steps.map(step => (
        <section key={step.step_number}>
          <strong>{step.step_number}. {step.instruction}</strong>
          {step.cues.length > 0 && <p>{step.cues.join(" · ")}</p>}
          <Evidence items={step.uncertainties} />
          <p className="print-note">{formatTimeRange(step.start, step.end)} {step.spoken}</p>
        </section>
      ))}
    </article>
  );
}
