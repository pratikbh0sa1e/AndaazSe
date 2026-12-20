import type {
  Confidence,
  HealthResponse,
  Ingredient,
  JobState,
  JobStatus,
  QuantityKind,
  Recipe,
  RecipeStep,
  Uncertainty,
} from "./types";

export const ALLOWED_EXTENSIONS = [".mp4", ".mov", ".mkv", ".webm", ".wav"] as const;
export const MAX_UPLOAD_MB = 200;
export const MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024;

interface ApiErrorBody {
  error?: {
    type?: string;
    message?: string;
    job_id?: string | null;
  };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function asString(value: unknown, field: string): string {
  if (typeof value !== "string") {
    throw new Error(`Unexpected server response: missing string '${field}'.`);
  }
  return value;
}

function asNullableString(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

function asStringArray(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is string => typeof item === "string");
}

function asConfidence(value: unknown): Confidence {
  if (value === "low" || value === "medium" || value === "high") return value;
  return "low";
}

function asQuantityKind(value: unknown): QuantityKind | null {
  if (
    value === "exact" ||
    value === "approximate" ||
    value === "vague" ||
    value === "unspecified"
  ) {
    return value;
  }
  return null;
}

function adaptUncertainties(raw: unknown): Uncertainty[] {
  if (!Array.isArray(raw)) return [];
  return raw.filter(isRecord).map((u) => ({
    term: typeof u.term === "string" ? u.term : "estimate",
    interpretation: asNullableString(u.interpretation),
    evidence: asNullableString(u.evidence),
    confidence: asConfidence(u.confidence),
  }));
}

function adaptIngredients(raw: unknown): Ingredient[] {
  if (!Array.isArray(raw)) return [];
  return raw.filter(isRecord).map((ing) => ({
    item: typeof ing.item === "string" ? ing.item : "Ingredient",
    qty: typeof ing.qty === "string" ? ing.qty : "andaza se",
    note: asNullableString(ing.note),
    quantity_kind: asQuantityKind(ing.quantity_kind),
    quantity_text: asNullableString(ing.quantity_text),
    source_span: asNullableString(ing.source_span),
    uncertainties: adaptUncertainties(ing.uncertainties),
  }));
}

function adaptSteps(raw: unknown): RecipeStep[] {
  if (!Array.isArray(raw)) return [];
  return raw.filter(isRecord).map((s, idx) => ({
    step_number: typeof s.step_number === "number" ? s.step_number : idx + 1,
    instruction: typeof s.instruction === "string" ? s.instruction : "",
    spoken: typeof s.spoken === "string" ? s.spoken : "",
    start: typeof s.start === "number" ? s.start : null,
    end: typeof s.end === "number" ? s.end : null,
    cues: asStringArray(s.cues),
    uncertainties: adaptUncertainties(s.uncertainties),
  }));
}

function adaptProviders(raw: unknown): Record<string, string> {
  if (!isRecord(raw)) return {};
  const out: Record<string, string> = {};
  for (const [k, v] of Object.entries(raw)) {
    if (typeof v === "string") out[k] = v;
  }
  return out;
}

export function adaptRecipe(raw: unknown): Recipe {
  if (!isRecord(raw)) {
    throw new Error("Unexpected server response: recipe payload is invalid.");
  }
  return {
    name: asString(raw.name, "recipe.name"),
    servings: asNullableString(raw.servings),
    intro: asStringArray(raw.intro),
    ingredients: adaptIngredients(raw.ingredients),
    tools: asStringArray(raw.tools),
    steps: adaptSteps(raw.steps),
    notes: asStringArray(raw.notes),
    generated_at: typeof raw.generated_at === "string" ? raw.generated_at : "",
    providers: adaptProviders(raw.providers),
    job_id: asString(raw.job_id, "recipe.job_id"),
  };
}

function asJobState(value: unknown): JobState {
  if (
    value === "queued" ||
    value === "running" ||
    value === "done" ||
    value === "failed"
  ) {
    return value;
  }
  throw new Error("Unexpected server response: invalid job status.");
}

export function adaptJobStatus(raw: unknown): JobStatus {
  if (!isRecord(raw)) {
    throw new Error("Unexpected server response: job status is invalid.");
  }
  return {
    job_id: asString(raw.job_id, "job_id"),
    status: asJobState(raw.status),
    stage: typeof raw.stage === "string" && raw.stage ? raw.stage : "queued",
    recipe: raw.recipe != null ? adaptRecipe(raw.recipe) : null,
    error: asNullableString(raw.error),
  };
}

export function adaptHealth(raw: unknown): HealthResponse {
  if (!isRecord(raw)) {
    throw new Error("Unexpected server response: health payload is invalid.");
  }
  return {
    status: typeof raw.status === "string" ? raw.status : "unknown",
    providers: adaptProviders(raw.providers),
  };
}

export function validateVideoFile(file: File): string | null {
  const lower = file.name.toLowerCase();
  const hasAllowedExt = ALLOWED_EXTENSIONS.some((ext) => lower.endsWith(ext));
  if (!hasAllowedExt) {
    return `Unsupported file type. Please choose ${ALLOWED_EXTENSIONS.join(", ")}.`;
  }
  if (file.size === 0) {
    return "The selected file is empty.";
  }
  if (file.size > MAX_UPLOAD_BYTES) {
    return `File is too large (${(file.size / (1024 * 1024)).toFixed(0)} MB). Maximum is ${MAX_UPLOAD_MB} MB.`;
  }
  return null;
}

async function parseErrorMessage(resp: Response, fallback: string): Promise<string> {
  try {
    const body = (await resp.json()) as ApiErrorBody;
    if (body.error?.message) {
      return body.error.message;
    }
  } catch {
    // Response was not JSON; fall back to HTTP status.
  }
  return `${fallback} (HTTP ${resp.status})`;
}

export async function uploadVideo(
  file: File,
  onProgress?: (percent: number) => void,
  language = "",
): Promise<string> {
  const form = new FormData();
  form.append("file", file);
  const url = language ? `/api/process?language=${encodeURIComponent(language)}` : "/api/process";

  if (onProgress && typeof XMLHttpRequest !== "undefined") {
    return new Promise<string>((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", url);
      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable && event.total > 0) {
          onProgress(Math.round((event.loaded / event.total) * 100));
        }
      };
      xhr.onload = () => {
        try {
          const parsed = JSON.parse(xhr.responseText) as unknown;
          if (xhr.status >= 200 && xhr.status < 300) {
            if (isRecord(parsed) && typeof parsed.job_id === "string") {
              resolve(parsed.job_id);
              return;
            }
            reject(new Error("Unexpected server response: missing job_id."));
            return;
          }
          const errMsg =
            isRecord(parsed) &&
            isRecord(parsed.error) &&
            typeof parsed.error.message === "string"
              ? parsed.error.message
              : `Upload failed (HTTP ${xhr.status})`;
          reject(new Error(errMsg));
        } catch {
          reject(new Error(`Upload failed (HTTP ${xhr.status})`));
        }
      };
      xhr.onerror = () => {
        reject(new Error("Network error while uploading video. Is the server running?"));
      };
      xhr.send(form);
    });
  }

  const resp = await fetch(url, {
    method: "POST",
    body: form,
  });
  if (!resp.ok) {
    throw new Error(await parseErrorMessage(resp, "Upload failed"));
  }
  const data = (await resp.json()) as unknown;
  if (!isRecord(data) || typeof data.job_id !== "string") {
    throw new Error("Unexpected server response: missing job_id.");
  }
  return data.job_id;
}

export async function cancelJob(jobId: string): Promise<JobStatus> {
  const resp = await fetch(`/api/jobs/${encodeURIComponent(jobId)}/cancel`, {
    method: "POST",
    signal: AbortSignal.timeout(15000),
  });
  if (!resp.ok) throw new Error(await parseErrorMessage(resp, "Could not cancel job"));
  return adaptJobStatus(await resp.json());
}

export async function fetchJob(jobId: string): Promise<JobStatus> {
  const resp = await fetch(`/api/jobs/${encodeURIComponent(jobId)}`, { signal: AbortSignal.timeout(15000) });
  if (!resp.ok) {
    throw new Error(await parseErrorMessage(resp, "Could not load job status"));
  }
  return adaptJobStatus(await resp.json());
}

export async function fetchRecipe(jobId: string): Promise<Recipe> {
  const resp = await fetch(`/api/recipes/${encodeURIComponent(jobId)}`);
  if (!resp.ok) {
    throw new Error(await parseErrorMessage(resp, "Could not load recipe"));
  }
  return adaptRecipe(await resp.json());
}

export async function fetchHealth(): Promise<HealthResponse> {
  const resp = await fetch("/api/health");
  if (!resp.ok) {
    throw new Error(await parseErrorMessage(resp, "Health check failed"));
  }
  return adaptHealth(await resp.json());
}

export function getRecipeHtmlUrl(jobId: string): string {
  return `/api/recipes/${encodeURIComponent(jobId)}/html`;
}
