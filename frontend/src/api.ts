import type { HealthResponse, JobStatus } from "./types";

interface ApiErrorBody {
  error?: {
    type?: string;
    message?: string;
    job_id?: string | null;
  };
}

async function parseErrorMessage(resp: Response, fallback: string): Promise<string> {
  try {
    const body = (await resp.json()) as ApiErrorBody;
    if (body.error?.message) {
      return body.error.message;
    }
  } catch {
    // Response was not JSON; fall back to status text.
  }
  return `${fallback} (HTTP ${resp.status})`;
}

export async function uploadVideo(file: File): Promise<string> {
  const form = new FormData();
  form.append("file", file);
  const resp = await fetch("/api/process", {
    method: "POST",
    body: form,
  });
  if (!resp.ok) {
    throw new Error(await parseErrorMessage(resp, "Upload failed"));
  }
  const data = (await resp.json()) as { job_id: string };
  return data.job_id;
}

export async function fetchJob(jobId: string): Promise<JobStatus> {
  const resp = await fetch(`/api/jobs/${encodeURIComponent(jobId)}`);
  if (!resp.ok) {
    throw new Error(await parseErrorMessage(resp, "Could not load job status"));
  }
  return (await resp.json()) as JobStatus;
}

export async function fetchHealth(): Promise<HealthResponse> {
  const resp = await fetch("/api/health");
  if (!resp.ok) {
    throw new Error(await parseErrorMessage(resp, "Health check failed"));
  }
  return (await resp.json()) as HealthResponse;
}
