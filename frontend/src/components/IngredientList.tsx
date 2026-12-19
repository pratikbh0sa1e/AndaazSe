import { ShoppingBasket } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { UncertaintyBadge } from "@/components/UncertaintyBadge";
import type { Ingredient } from "@/types";

interface IngredientListProps {
  ingredients: Ingredient[];
}

export function IngredientList({ ingredients }: IngredientListProps) {
  return (
    <Card className="print-break-inside-avoid">
      <CardHeader className="pb-3">
        <CardTitle className="flex items-center gap-2">
          <ShoppingBasket className="h-5 w-5 text-[var(--accent)]" aria-hidden="true" />
          <span>Ingredients</span>
        </CardTitle>
        <p className="text-xs text-[var(--ink-muted)]">
          Dadi&apos;s original quantities preserved — never converted into fake grams.
        </p>
      </CardHeader>
      <CardContent>
        {ingredients.length === 0 ? (
          <p className="text-sm text-[var(--ink-muted)]">
            No explicit ingredients extracted.
          </p>
        ) : (
          <ul className="divide-y divide-[var(--border)]">
            {ingredients.map((ing, idx) => (
              <li
                key={`${ing.item}-${idx}`}
                className="flex flex-col gap-2 py-3 first:pt-0 last:pb-0"
              >
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <span className="font-semibold text-[var(--ink)]">{ing.item}</span>
                  <span className="rounded-lg bg-[var(--surface-muted)] px-2.5 py-0.5 font-[var(--font-mono)] text-xs font-semibold text-[var(--ink)]">
                    {ing.qty}
                  </span>
                </div>
                {ing.note && (
                  <p className="text-xs text-[var(--ink-muted)]">{ing.note}</p>
                )}
                {ing.uncertainties.length > 0 && (
                  <div className="flex flex-wrap gap-1.5 pt-0.5">
                    {ing.uncertainties.map((u, uIdx) => (
                      <UncertaintyBadge key={`${u.term}-${uIdx}`} uncertainty={u} />
                    ))}
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
