import { useEffect, useState } from "react";
import { fetchJob } from "../api";
import type { JobStatus } from "../types";

export const POLL_INTERVAL_MS = 2000;

interface UseJobResult {
  job: JobStatus | null;
  pollError: string | null;
}

export function useJob(jobId: string | null): UseJobResult {
  const [job, setJob] = useState<JobStatus | null>(null);
  const [pollError, setPollError] = useState<string | null>(null);

  useEffect(() => {
    if (!jobId) {
      setJob(null);
      setPollError(null);
      return;
    }

    let cancelled = false;
    let timerId: number | undefined;

    const poll = async () => {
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
  }, [jobId]);

  return { job, pollError };
}
