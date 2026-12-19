export type Confidence = "low" | "medium" | "high";

export type QuantityKind = "exact" | "approximate" | "vague" | "unspecified";

export interface Uncertainty {
  term: string;
  interpretation: string | null;
  evidence: string | null;
  confidence: Confidence;
}

export interface Ingredient {
  item: string;
  qty: string;
  note: string | null;
  quantity_kind?: QuantityKind | null;
  quantity_text?: string | null;
  source_span?: string | null;
  uncertainties: Uncertainty[];
}

export interface RecipeStep {
  step_number: number;
  instruction: string;
  spoken: string;
  start: number | null;
  end: number | null;
  cues: string[];
  uncertainties: Uncertainty[];
}

export interface Recipe {
  name: string;
  servings: string | null;
  intro?: string[];
  ingredients: Ingredient[];
  tools: string[];
  steps: RecipeStep[];
  notes: string[];
  generated_at: string;
  providers: Record<string, string>;
  job_id: string;
}

export type JobState = "queued" | "running" | "done" | "failed";

export interface JobStatus {
  job_id: string;
  status: JobState;
  stage: string;
  recipe: Recipe | null;
  error: string | null;
}

export interface HealthResponse {
  status: string;
  providers: Record<string, string>;
}

export interface RecentRecipeEntry {
  job_id: string;
  name: string;
  generated_at: string;
  providers: Record<string, string>;
  uncertaintyCount: number;
  stepCount: number;
}
