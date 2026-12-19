import { useCallback, useEffect, useState } from "react";
import { fetchJob } from "../api";
import type { JobStatus } from "../types";

export const POLL_INTERVAL_MS = 2000;
export const MAX_POLL_DURATION_MS = 10 * 60 * 1000;

interface UseJobResult {
  job: JobStatus | null;
  pollError: string | null;
  isTimedOut: boolean;
  retryPolling: () => void;
}

export function useJob(jobId: string | null): UseJobResult {
  const [job, setJob] = useState<JobStatus | null>(null);
  const [pollError, setPollError] = useState<string | null>(null);
  const [isTimedOut, setIsTimedOut] = useState(false);
  const [retryNonce, setRetryNonce] = useState(0);

  const retryPolling = useCallback(() => {
    setPollError(null);
    setIsTimedOut(false);
    setRetryNonce((n) => n + 1);
  }, []);

  useEffect(() => {
    if (!jobId) {
      setJob(null);
      setPollError(null);
      setIsTimedOut(false);
      return;
    }

    let cancelled = false;
    let timerId: number | undefined;
    const startedAt = Date.now();

    const poll = async () => {
      if (Date.now() - startedAt > MAX_POLL_DURATION_MS) {
        if (!cancelled) {
          setIsTimedOut(true);
          setPollError("Processing is taking longer than expected (10 min timeout).");
        }
        return;
      }

      try {
        const status = await fetchJob(jobId);
        if (cancelled) return;
        setJob(status);
        setPollError(null);
        if (status.status !== "done" && status.status !== "failed") {
          timerId = window.setTimeout(() => {
            void poll();
          }, POLL_INTERVAL_MS);
        }
      } catch (err) {
        if (cancelled) return;
        setPollError(err instanceof Error ? err.message : "Failed to check job status.");
      }
    };

    void poll();

    return () => {
      cancelled = true;
      if (timerId !== undefined) {
        window.clearTimeout(timerId);
      }
    };
  }, [jobId, retryNonce]);

  return { job, pollError, isTimedOut, retryPolling };
}
