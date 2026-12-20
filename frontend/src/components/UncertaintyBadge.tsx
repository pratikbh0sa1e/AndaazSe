import { AlertTriangle, Eye, Info } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import type { Uncertainty } from "@/types";

interface UncertaintyBadgeProps {
  uncertainty: Uncertainty;
}

export function UncertaintyBadge({ uncertainty }: UncertaintyBadgeProps) {
  const unclear = uncertainty.term === "unclear ingredient";
  const label = unclear ? "Check transcript" : "Dadi's estimate";
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button
          type="button"
          className="inline-flex items-center gap-1.5 rounded-full border border-[var(--warn-border)] bg-[var(--warn-bg)] px-3 py-1 text-xs font-semibold text-[var(--warn-text)] shadow-xs transition-transform hover:scale-[1.02] cursor-pointer"
          aria-label={`${label}: ${uncertainty.term} (${uncertainty.confidence} confidence). Click for details.`}
        >
          <AlertTriangle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          <span>
            {label}: &ldquo;{uncertainty.term}&rdquo;
          </span>
          <Badge variant="outline" className="ml-0.5 border-[var(--warn-border)]/40 px-1.5 py-0 text-[10px] uppercase">
            {uncertainty.confidence}
          </Badge>
          {uncertainty.interpretation && (
            <span className="sr-only">{uncertainty.interpretation}</span>
          )}
          {uncertainty.evidence && (
            <span className="sr-only">{uncertainty.evidence}</span>
          )}
        </button>
      </PopoverTrigger>
      <PopoverContent className="space-y-2.5">
        <div className="flex items-center justify-between gap-2">
          <span className="font-[var(--font-heading)] text-sm font-bold text-[var(--ink)]">
            &ldquo;{uncertainty.term}&rdquo;
          </span>
          <Badge variant="warn">{uncertainty.confidence} confidence</Badge>
        </div>

        <div className="space-y-1 text-xs leading-relaxed text-[var(--ink-muted)]">
          <div className="flex items-start gap-1.5">
            <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--accent)]" aria-hidden="true" />
            <div>
              <span className="font-semibold text-[var(--ink)]">
                {unclear ? "Uncertain ingredient" : "Possible interpretation (not an exact measurement)"}:{" "}
              </span>
              {unclear
                ? "Check the audio before using this ingredient or amount."
                : uncertainty.interpretation ?? "Left to your judgement — no exact amount stated."}
            </div>
          </div>

          <div className="flex items-start gap-1.5">
            <Eye className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--accent)]" aria-hidden="true" />
            <div>
              <span className="font-semibold text-[var(--ink)]">Evidence: </span>
              {uncertainty.evidence ?? "No visual evidence (audio only)."}
            </div>
          </div>
        </div>
      </PopoverContent>
    </Popover>
  );
}
