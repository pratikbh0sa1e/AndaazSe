import { Clock, ChefHat, Trash2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import type { RecentRecipeEntry } from "@/types";

interface RecentRecipesProps {
  items: RecentRecipeEntry[];
  onSelect: (jobId: string) => void;
  onClear: () => void;
  loadingId: string | null;
}

export function RecentRecipes({
  items,
  onSelect,
  onClear,
  loadingId,
}: RecentRecipesProps) {
  return (
    <section aria-labelledby="recent-recipes-title" className="space-y-3">
      <div className="flex items-center justify-between gap-2">
        <h2
          id="recent-recipes-title"
          className="font-[var(--font-heading)] text-base font-bold uppercase tracking-wider text-[var(--ink-muted)]"
        >
          Recent recipes
        </h2>
        {items.length > 0 && (
          <Button variant="ghost" size="sm" onClick={onClear}>
            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Clear history</span>
          </Button>
        )}
      </div>

      {items.length === 0 ? (
        <Card className="border-dashed bg-[var(--surface-muted)]/40 p-6 text-center">
          <p className="text-sm text-[var(--ink-muted)]">
            No recent recipes yet in this browser. Upload a cooking clip above to extract your first recipe!
          </p>
        </Card>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {items.map((entry) => (
            <button
              key={entry.job_id}
              type="button"
              disabled={loadingId === entry.job_id}
              onClick={() => onSelect(entry.job_id)}
              className="flex flex-col items-start gap-2 rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 text-left shadow-[var(--shadow-sm)] transition-all hover:border-[var(--accent)]/60 hover:shadow-[var(--shadow-md)] cursor-pointer disabled:opacity-60"
            >
              <div className="flex w-full items-start justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 font-[var(--font-heading)] font-bold text-[var(--ink)]">
                  <ChefHat className="h-4 w-4 shrink-0 text-[var(--accent)]" aria-hidden="true" />
                  <span className="line-clamp-1">{entry.name}</span>
                </span>
              </div>
              <div className="flex flex-wrap items-center gap-1.5 text-xs text-[var(--ink-muted)]">
                <Badge variant="secondary">{entry.stepCount} steps</Badge>
                {entry.uncertaintyCount > 0 && (
                  <Badge variant="warn">
                    {entry.uncertaintyCount} estimates
                  </Badge>
                )}
              </div>
              <div className="mt-auto flex items-center gap-1.5 pt-1 font-[var(--font-mono)] text-[11px] text-[var(--ink-muted)]">
                <Clock className="h-3 w-3" aria-hidden="true" />
                <span>{entry.job_id}</span>
              </div>
            </button>
          ))}
        </div>
      )}
    </section>
  );
}
