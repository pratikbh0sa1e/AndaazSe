import type { Ingredient } from "../types";
import { UncertaintyBadge } from "./UncertaintyBadge";

interface IngredientListProps {
  ingredients: Ingredient[];
  tools: string[];
  notes: string[];
}

export function IngredientList({ ingredients, tools, notes }: IngredientListProps) {
  return (
    <aside className="card">
      <h2>Ingredients</h2>
      <ul>
        {ingredients.map((ing, idx) => (
          <li key={`${ing.item}-${idx}`}>
            <strong>{ing.item}</strong>: <span>{ing.qty}</span>
            {ing.note && <div className="subtitle">{ing.note}</div>}
            <div>
              {ing.uncertainties.map((unc, uIdx) => (
                <UncertaintyBadge key={`${unc.term}-${uIdx}`} uncertainty={unc} />
              ))}
            </div>
          </li>
        ))}
      </ul>

      {tools.length > 0 && (
        <>
          <h3>Tools</h3>
          <p>{tools.join(", ")}</p>
        </>
      )}

      {notes.length > 0 && (
        <>
          <h3>Notes</h3>
          <ul>
            {notes.map((note, idx) => (
              <li key={idx}>{note}</li>
            ))}
          </ul>
        </>
      )}
    </aside>
  );
}
