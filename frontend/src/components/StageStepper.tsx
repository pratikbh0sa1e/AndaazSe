import { useEffect, useState } from "react";
import { CheckCircle2, Loader2, RotateCcw, AlertCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import type { JobState } from "@/types";

const STAGES = [
  { key: "frames", label: "Preparing frames", hint: "Extracting audio & key video frames" },
  { key: "stt", label: "Transcribing speech", hint: "Listening to Dadi's Hinglish commentary" },
  { key: "vision", label: "Analysing frames", hint: "Checking visual cues in the pan/cooker" },
  { key: "agent", label: "Writing recipe", hint: "Preserving vague terms & sensory cues" },
] as const;

function resolveActiveIndex(stage: string, status: JobState | undefined): number {
  if (status === "done" || stage === "done") return STAGES.length;
  if (stage === "agent" || stage === "recipe") return 3;
  if (stage === "vision") return 2;
  if (stage === "stt") return 1;
  return 0;
}

interface StageStepperProps {
  jobId: string;
  stage: string;
  status: JobState | undefined;
  errorMessage: string | null;
  isSlow?: boolean;
  onCancel: () => void;
  onRetryPolling?: () => void;
}

export function StageStepper({
  jobId,
  stage,
  status,
  errorMessage,
  isSlow,
  onCancel,
  onRetryPolling,
}: StageStepperProps) {
  const [elapsedSec, setElapsedSec] = useState(0);

  useEffect(() => {
    setElapsedSec(0);
    if (status === "done" || status === "failed") return;
    const id = window.setInterval(() => {
      setElapsedSec((prev) => prev + 1);
    }, 1000);
    return () => window.clearInterval(id);
  }, [jobId, status]);

  const activeIdx = resolveActiveIndex(stage, status);
  const progressPct =
    status === "done"
      ? 100
      : Math.min(95, Math.round(((activeIdx + 0.5) / STAGES.length) * 100));

  const mins = Math.floor(elapsedSec / 60);
  const secs = (elapsedSec % 60).toString().padStart(2, "0");

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader className="flex-row flex-wrap items-center justify-between gap-3">
          <div>
            <CardTitle>
              {status === "failed" ? "Processing failed" : "Cooking up your recipe…"}
            </CardTitle>
            <p className="mt-1 text-sm text-[var(--ink-muted)]">
              Job <code className="font-[var(--font-mono)] text-xs">{jobId}</code> · Elapsed{" "}
              <span className="font-[var(--font-mono)]">{mins}:{secs}</span>
            </p>
          </div>
          <div className="flex items-center gap-2">
            {onRetryPolling && errorMessage && status !== "failed" && (
              <Button variant="secondary" size="sm" onClick={onRetryPolling}>
                Retry check
              </Button>
            )}
            <Button variant="outline" size="sm" onClick={onCancel}>
              <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{status === "failed" ? "Try another video" : "Cancel job"}</span>
            </Button>
          </div>
        </CardHeader>

        <CardContent className="space-y-5">
          {isSlow && !errorMessage && <p role="status">Still processing. Checking every 10 seconds.</p>}
          {errorMessage ? (
            <div
              role="alert"
              className="flex items-start gap-3 rounded-xl border border-[var(--danger-border)] bg-[var(--danger-bg)] p-4 text-sm text-[var(--danger-text)]"
            >
              <AlertCircle className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
              <div className="space-y-1">
                <p className="font-semibold">Something went wrong</p>
                <p>{errorMessage}</p>
              </div>
            </div>
          ) : (
            <>
              <div
                role="progressbar"
                aria-valuenow={progressPct}
                aria-valuemin={0}
                aria-valuemax={100}
                aria-label="Recipe extraction progress"
                className="h-2 w-full overflow-hidden rounded-full bg-[var(--surface-muted)]"
              >
                <div
                  className="h-full rounded-full bg-[var(--accent)] transition-all duration-500"
                  style={{ width: `${progressPct}%` }}
                />
              </div>

              <ol
                aria-label="Processing stages"
                aria-live="polite"
                className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4"
              >
                {STAGES.map((s, idx) => {
                  const isDone = idx < activeIdx;
                  const isActive = idx === activeIdx && status !== "done";
                  return (
                    <li
                      key={s.key}
                      aria-current={isActive ? "step" : undefined}
                      className={cn(
                        "flex items-start gap-3 rounded-xl border p-3.5 transition-colors",
                        isDone &&
                          "border-[var(--success-border)]/40 bg-[var(--success-bg)]/40",
                        isActive &&
                          "border-[var(--accent)] bg-[var(--accent-soft)]/50",
                        !isDone && !isActive && "border-[var(--border)] opacity-60",
                      )}
                    >
                      <div className="mt-0.5 shrink-0">
                        {isDone ? (
                          <CheckCircle2
                            className="h-4 w-4 text-[var(--success-border)]"
                            aria-hidden="true"
                          />
                        ) : isActive ? (
                          <Loader2
                            className="h-4 w-4 animate-spin text-[var(--accent)]"
                            aria-hidden="true"
                          />
                        ) : (
                          <span className="flex h-4 w-4 items-center justify-center rounded-full border border-[var(--border)] text-[10px] font-bold">
                            {idx + 1}
                          </span>
                        )}
                      </div>
                      <div className="min-w-0">
                        <p className="text-sm font-bold leading-tight text-[var(--ink)]">
                          {s.label}
                        </p>
                        <p className="mt-0.5 text-xs text-[var(--ink-muted)]">
                          {s.hint}
                        </p>
                      </div>
                    </li>
                  );
                })}
              </ol>
            </>
          )}
        </CardContent>
      </Card>

      {!errorMessage && (
        <div aria-hidden="true" className="grid gap-4 md:grid-cols-3">
          <Card className="p-5 space-y-3">
            <Skeleton className="h-5 w-28" />
            <Skeleton className="h-4 w-full" />
            <Skeleton className="h-4 w-4/5" />
            <Skeleton className="h-4 w-3/4" />
          </Card>
          <Card className="p-5 space-y-3 md:col-span-2">
            <Skeleton className="h-5 w-36" />
            <Skeleton className="h-16 w-full" />
            <Skeleton className="h-16 w-full" />
          </Card>
        </div>
      )}
    </div>
  );
}
