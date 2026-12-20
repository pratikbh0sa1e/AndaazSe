import { useCallback, useEffect, useState } from "react";
import { fetchJob } from "../api";
import type { JobStatus } from "../types";

export const POLL_INTERVAL_MS = 2000;
export const SLOW_JOB_MS = 10 * 60 * 1000;

interface UseJobResult {
  job: JobStatus | null;
  pollError: string | null;
  isSlow: boolean;
  retryPolling: () => void;
}

export function useJob(jobId: string | null): UseJobResult {
  const [job, setJob] = useState<JobStatus | null>(null);
  const [pollError, setPollError] = useState<string | null>(null);
  const [isSlow, setIsSlow] = useState(false);
  const [retryNonce, setRetryNonce] = useState(0);

  const retryPolling = useCallback(() => {
    setPollError(null);
    setIsSlow(false);
    setRetryNonce((n) => n + 1);
  }, []);

  useEffect(() => {
    if (!jobId) {
      setJob(null);
      setPollError(null);
      setIsSlow(false);
      return;
    }

    let cancelled = false;
    let timerId: number | undefined;
    const startedAt = Date.now();

    let failures = 0;
    const poll = async () => {
      const slow = Date.now() - startedAt > SLOW_JOB_MS;
      setIsSlow(slow);
      try {
        const status = await fetchJob(jobId);
        if (cancelled) return;
        failures = 0;
        setJob(status);
        setPollError(null);
        if (status.status !== "done" && status.status !== "failed") {
          timerId = window.setTimeout(() => {
            void poll();
          }, slow ? 10000 : POLL_INTERVAL_MS);
        }
      } catch (err) {
        if (cancelled) return;
        const message = err instanceof Error ? err.message : "Failed to check job status.";
        if (++failures > 5) {
          setPollError(message);
          return;
        }
        const delay = Math.min(30000, POLL_INTERVAL_MS * 2 ** (failures - 1));
        setPollError(`${message} Retrying in ${delay / 1000}s.`);
        timerId = window.setTimeout(() => void poll(), delay);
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

  return { job: job?.job_id === jobId ? job : null, pollError, isSlow, retryPolling };
}
