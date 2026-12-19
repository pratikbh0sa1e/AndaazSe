import { useEffect, useRef, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Monitor,
  Sparkles,
  X,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { UncertaintyBadge } from "@/components/UncertaintyBadge";
import { formatTimeRange } from "@/lib/formatRecipe";
import type { RecipeStep } from "@/types";

interface CookModeProps {
  recipeName: string;
  steps: RecipeStep[];
  onClose: () => void;
}

export function CookMode({ recipeName, steps, onClose }: CookModeProps) {
  const [index, setIndex] = useState(0);
  const [wakeLocked, setWakeLocked] = useState(false);
  const touchStartX = useRef<number | null>(null);

  const step = steps[index];

  useEffect(() => {
    let sentinel: WakeLockSentinel | null = null;
    let active = true;

    async function acquireWakeLock() {
      try {
        if ("wakeLock" in navigator && navigator.wakeLock) {
          sentinel = await navigator.wakeLock.request("screen");
          if (active) setWakeLocked(true);
        }
      } catch {
        if (active) setWakeLocked(false);
      }
    }

    void acquireWakeLock();
    return () => {
      active = false;
      void sentinel?.release();
    };
  }, []);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        onClose();
      } else if (e.key === "ArrowRight") {
        setIndex((i) => Math.min(steps.length - 1, i + 1));
      } else if (e.key === "ArrowLeft") {
        setIndex((i) => Math.max(0, i - 1));
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [steps.length, onClose]);

  if (!step) return null;

  const timeRange = formatTimeRange(step.start, step.end);

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`Cook mode: ${recipeName}`}
      onTouchStart={(e) => {
        touchStartX.current = e.touches[0]?.clientX ?? null;
      }}
      onTouchEnd={(e) => {
        const startX = touchStartX.current;
        const endX = e.changedTouches[0]?.clientX;
        if (startX == null || endX == null) return;
        const delta = endX - startX;
        if (delta < -50) setIndex((i) => Math.min(steps.length - 1, i + 1));
        if (delta > 50) setIndex((i) => Math.max(0, i - 1));
        touchStartX.current = null;
      }}
      className="fixed inset-0 z-50 flex flex-col bg-[var(--bg)] text-[var(--ink)]"
    >
      <div className="flex items-center justify-between gap-3 border-b border-[var(--border)] bg-[var(--surface)] px-4 py-3.5 sm:px-8">
        <div className="min-w-0">
          <p className="truncate font-[var(--font-heading)] text-sm font-bold text-[var(--ink-muted)]">
            {recipeName}
          </p>
          <p className="text-xs font-semibold text-[var(--accent)]">
            Step {index + 1} of {steps.length}
          </p>
        </div>

        <div className="flex items-center gap-2">
          <Badge variant={wakeLocked ? "success" : "secondary"}>
            <Monitor className="h-3 w-3" aria-hidden="true" />
            <span>{wakeLocked ? "Screen awake" : "Wake lock unavailable"}</span>
          </Badge>
          <Button variant="outline" size="sm" onClick={onClose}>
            <X className="h-4 w-4" aria-hidden="true" />
            <span>Exit</span>
          </Button>
        </div>
      </div>

      <main className="mx-auto flex w-full max-w-3xl flex-1 flex-col justify-center gap-6 px-6 py-8">
        <div className="flex items-center gap-3">
          <span className="flex h-11 w-11 items-center justify-center rounded-2xl bg-[var(--accent)] font-[var(--font-heading)] text-lg font-extrabold text-[var(--accent-fg)]">
            {step.step_number}
          </span>
          {timeRange && (
            <Badge variant="secondary" className="font-[var(--font-mono)] text-sm">
              {timeRange}
            </Badge>
          )}
        </div>

        <p className="font-[var(--font-heading)] text-[clamp(1.5rem,3vw,2.25rem)] font-bold leading-snug text-[var(--ink)]">
          {step.instruction}
        </p>

        {step.cues.length > 0 && (
          <div className="flex flex-wrap gap-2">
            {step.cues.map((cue, idx) => (
              <Badge key={`${cue}-${idx}`} variant="success" className="px-3 py-1 text-sm">
                <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Cue: {cue}</span>
              </Badge>
            ))}
          </div>
        )}

        {step.uncertainties.length > 0 && (
          <div className="flex flex-wrap gap-2">
            {step.uncertainties.map((u, idx) => (
              <UncertaintyBadge key={`${u.term}-${idx}`} uncertainty={u} />
            ))}
          </div>
        )}

        {step.spoken && (
          <p className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 text-base text-[var(--ink-muted)]">
            <span className="font-semibold text-[var(--ink)]">Dadi said: </span>
            &ldquo;{step.spoken}&rdquo;
          </p>
        )}
      </main>

      <div className="border-t border-[var(--border)] bg-[var(--surface)] px-4 py-4 sm:px-8">
        <div className="mx-auto flex max-w-3xl items-center justify-between gap-4">
          <Button
            variant="outline"
            size="lg"
            className="min-h-14 flex-1 sm:flex-none sm:px-8"
            disabled={index === 0}
            onClick={() => setIndex((i) => Math.max(0, i - 1))}
          >
            <ChevronLeft className="h-5 w-5" aria-hidden="true" />
            <span>Previous</span>
          </Button>
          <span className="hidden text-xs text-[var(--ink-muted)] sm:inline">
            Use ← / → arrow keys or swipe
          </span>
          <Button
            variant="default"
            size="lg"
            className="min-h-14 flex-1 sm:flex-none sm:px-8"
            disabled={index >= steps.length - 1}
            onClick={() => setIndex((i) => Math.min(steps.length - 1, i + 1))}
          >
            <span>Next step</span>
            <ChevronRight className="h-5 w-5" aria-hidden="true" />
          </Button>
        </div>
      </div>
    </div>
  );
}
