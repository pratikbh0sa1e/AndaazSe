import { ChevronDown, Clock, Quote, Sparkles } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { UncertaintyBadge } from "@/components/UncertaintyBadge";
import { formatTimeRange } from "@/lib/formatRecipe";
import type { RecipeStep } from "@/types";

interface StepCardProps {
  step: RecipeStep;
  showOriginalPrimary?: boolean;
  visualNote?: string;
  onSeek?: (seconds: number) => void;
}

export function StepCard({
  step,
  showOriginalPrimary = false,
  visualNote,
  onSeek,
}: StepCardProps) {
  const timeRange = formatTimeRange(step.start, step.end);
  const primaryText =
    showOriginalPrimary && step.spoken ? step.spoken : step.instruction;

  return (
    <Card
      data-testid="step-card"
      className="print-break-inside-avoid p-5 sm:p-6 transition-all duration-200 hover:shadow-[var(--shadow-md)]"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-[var(--accent)] font-[var(--font-heading)] text-sm font-extrabold text-[var(--accent-fg)]">
            {step.step_number}
          </span>
          <h3 className="font-[var(--font-heading)] text-base font-bold text-[var(--ink)]">
            Step {step.step_number}
          </h3>
        </div>
        {timeRange && (
          <Badge variant="secondary" className="font-[var(--font-mono)] text-xs">
            <Clock className="h-3 w-3" aria-hidden="true" />
            {onSeek && step.start !== null ? (
              <button type="button" className="cursor-pointer underline underline-offset-2"
                aria-label={`Watch step ${step.step_number} at ${timeRange}`}
                onClick={() => onSeek(step.start!)}>{timeRange}</button>
            ) : <span>{timeRange}</span>}
          </Badge>
        )}
      </div>

      <p className="mt-3 text-base leading-relaxed text-[var(--ink)] sm:text-[1.0625rem]">
        {primaryText}
      </p>

      {step.cues.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-1.5">
          {step.cues.map((cue, idx) => (
            <Badge key={`${cue}-${idx}`} variant="success" className="font-medium">
              <Sparkles className="h-3 w-3 shrink-0" aria-hidden="true" />
              <span>Cue: {cue}</span>
            </Badge>
          ))}
        </div>
      )}

      {step.uncertainties.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-2">
          {step.uncertainties.map((u, idx) => (
            <UncertaintyBadge key={`${u.term}-${idx}`} uncertainty={u} />
          ))}
        </div>
      )}

      {visualNote && (
        <p className="mt-2 text-xs text-[var(--ink-muted)]">
          Visual: {visualNote}
        </p>
      )}

      {step.spoken && (
        <details className="group mt-4 rounded-xl border border-[var(--border)] bg-[var(--surface-muted)]/50 px-3.5 py-2.5 text-sm">
          <summary className="flex cursor-pointer list-none items-center justify-between gap-2 font-semibold text-[var(--ink-muted)] hover:text-[var(--ink)]">
            <span className="inline-flex items-center gap-1.5">
              <Quote className="h-3.5 w-3.5 text-[var(--accent)]" aria-hidden="true" />
              <span>
                {showOriginalPrimary
                  ? "Recipe instruction"
                  : "Original spoken quote (Dadi)"}
              </span>
            </span>
            <ChevronDown
              className="h-4 w-4 transition-transform duration-150 group-open:rotate-180"
              aria-hidden="true"
            />
          </summary>
          <p className="mt-2 leading-relaxed text-[var(--ink)]">
            {showOriginalPrimary ? step.instruction : step.spoken}
          </p>
        </details>
      )}
    </Card>
  );
}
