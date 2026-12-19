import { useState } from "react";
import { Plus, X } from "lucide-react";
import type { Recipe } from "@/types";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";

interface Props {
  recipe: Recipe;
  onSeek: (seconds: number) => void;
  onCancel: () => void;
  onSave: (recipe: Recipe) => void;
}
const field = "w-full rounded-lg border bg-[var(--surface)] px-3 py-2 text-sm text-[var(--ink)]";

export function RecipeEditor({ recipe, onCancel, onSave, onSeek }: Props) {
  const [draft, setDraft] = useState(recipe);
  const { ingredients, steps } = draft;
  return (
    <Card className="no-print p-5">
      <form className="space-y-5" onSubmit={event => {
        event.preventDefault();
        onSave({ ...draft, notes: [...new Set([...draft.notes, "Edited in this browser. Original speech retained."])] });
      }}>
        <div>
          <h2 className="text-xl font-bold">Review recipe</h2>
          <p className="text-sm text-[var(--ink-muted)]">Changes stay in this browser. The original upload and recipe are preserved.</p>
        </div>
        <label className="block text-sm font-medium">Recipe name
          <input required pattern=".*\S.*" className={field} value={draft.name}
            onChange={e => setDraft({ ...draft, name: e.target.value })} />
        </label>
        <fieldset className="space-y-2">
          <legend className="mb-2 font-semibold">Ingredients and original batch quantities</legend>
          {ingredients.map((ing, i) => (
            <div key={i} className="grid grid-cols-[1.5fr_1fr_auto] gap-2">
              {(["item", "qty"] as const).map(prop => (
                <input key={prop} aria-label={`${prop === "item" ? "Ingredient" : "Quantity"} ${i + 1}`}
                  required pattern=".*\S.*" className={field} value={ing[prop]}
                  onChange={e => setDraft({ ...draft, ingredients: ingredients.map((row, j) =>
                    i !== j ? row : { ...row, [prop]: e.target.value, note: "User correction",
                      quantity_kind: "unspecified", quantity_text: null, source_span: null, uncertainties: [] }) })} />
              ))}
              <Button variant="ghost" type="button" size="icon" aria-label={`Remove ingredient ${i + 1}`}
                onClick={() => setDraft({ ...draft, ingredients: ingredients.filter((_, j) => i !== j) })}><X size={16} /></Button>
            </div>
          ))}
          <Button size="sm" type="button" variant="outline" onClick={() => setDraft({ ...draft,
            ingredients: [...ingredients, { item: "", qty: "", note: "User addition", uncertainties: [] }] })}>
            <Plus size={15} /> Add ingredient
          </Button>
        </fieldset>
        <fieldset className="space-y-3">
          <legend className="font-semibold">Instructions</legend>
          {steps.map((step, i) => (
            <div key={i} className="space-y-1 text-sm">
              <div className="flex items-center justify-between">
                <label htmlFor={`edit-step-${i}`}>Step {i + 1}</label>
                {step.start !== null && <Button type="button" variant="outline" size="sm"
                  onClick={() => onSeek(step.start!)}>Watch at {step.start.toFixed(1)}s</Button>}
              </div>
              <span className="block text-xs text-[var(--ink-muted)]">{step.spoken}</span>
              <textarea id={`edit-step-${i}`} className={field} required value={step.instruction}
                onChange={e => setDraft({ ...draft, steps: steps.map((row, j) =>
                  i !== j ? row : { ...row, instruction: e.target.value }) })} />
            </div>
          ))}
        </fieldset>
        <div className="flex gap-2">
          <Button disabled={steps.some(step => !step.instruction.trim())}>Save changes</Button>
          <Button type="button" variant="ghost" onClick={onCancel}>Cancel</Button>
        </div>
      </form>
    </Card>
  );
}
