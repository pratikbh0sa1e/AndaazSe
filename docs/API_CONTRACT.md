# Andaaz Se — Backend API Contract (Observed)

Verified against `andaaz-serve` (`http://localhost:8000`) on `2026-12-20` with `backend/data/sample60.mp4`.

## Common Headers & Error Shape
- **`X-Job-Id`**: Returned on API responses (e.g. `4aa2cecb4c61`, `d209f7aeb22e`).
- **Error body** (`400`, `404`, `502`, `500`):
  ```json
  {
    "error": {
      "type": "InputError",
      "message": "Unsupported file type '.txt'. Allowed: .mkv, .mov, .mp4, .wav, .webm",
      "job_id": "4aa2cecb4c61"
    }
  }
  ```

## Endpoints

### `GET /api/health`
- **Response (`200 OK`)**:
  ```json
  {
    "status": "ok",
    "providers": {
      "stt": "local",
      "vision": "gemini",
      "llm": "gemini",
      "storage": "local",
      "agent": "strands"
    }
  }
  ```

### `POST /api/process`
- **Request**: `multipart/form-data` with `file` field.
  - Allowed extensions: `.mkv`, `.mov`, `.mp4`, `.wav`, `.webm`
  - Max size: `200 MB` (env-configurable on backend)
- **Response (`200 OK`)**: `{"job_id": "d209f7aeb22e"}` (plus `X-Job-Id` header)
- **Error (`400 Bad Request`)**: `InputError` JSON when extension/size is invalid.

### `GET /api/jobs/{job_id}`
- **Response (`200 OK`)**:
  - `status`: `"queued" | "running" | "done" | "failed"`
  - `stage`: `"queued" | "frames" | "stt" | "vision" | "agent" | "recipe" | "done"` (observed order: `queued → frames → stt → vision → agent → done`)
  - `recipe`: `Recipe | null` (populated when `status === "done"`)
  - `error`: `string | null` (populated when `status === "failed"`)
- **Error (`404 Not Found`)**: `NotFoundError` JSON when `job_id` does not exist.

### `GET /api/recipes/{job_id}`
- **Response (`200 OK`)**: `Recipe` JSON:
  - `name: string`
  - `servings: string | null`
  - `intro: string[]` (optional on older payloads; array of intro lines)
  - `ingredients: Ingredient[]` (`item`, `qty`, `note: string | null`, `quantity_kind?: "exact" | "approximate" | "vague" | "unspecified" | null`, `quantity_text?: string | null`, `source_span?: string | null`, `uncertainties: Uncertainty[]`)
  - `tools: string[]`
  - `steps: RecipeStep[]` (`step_number`, `instruction`, `spoken`, `start: number | null`, `end: number | null`, `cues: string[]`, `uncertainties: Uncertainty[]`)
  - `notes: string[]`
  - `generated_at: string` (ISO-8601 UTC)
  - `providers: Record<string, string>`
  - `job_id: string`

### `GET /api/recipes/{job_id}/html`
- **Response (`200 OK`)**: `text/html; charset=utf-8` self-contained printable recipe HTML.

### Notes
- `GET /api/jobs` is **not** exposed by the backend (`404 {"detail":"Not Found"}`). Recent recipes are tracked client-side via `localStorage` and hydrated from `GET /api/recipes/{job_id}`.
