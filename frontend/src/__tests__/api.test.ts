import { describe, expect, it, vi } from "vitest";
import {
  adaptHealth,
  adaptJobStatus,
  adaptRecipe,
  fetchJob,
  MAX_UPLOAD_BYTES,
  validateVideoFile,
} from "../api";
import healthFixture from "../test/fixtures/health.json";
import jobRunningFixture from "../test/fixtures/job_running.json";
import jobDoneFixture from "../test/fixtures/job_done.json";
import recipeFixture from "../test/fixtures/recipe.json";
import err400Fixture from "../test/fixtures/error_400_bad_ext.json";

describe("api adapters and validation", () => {
  it("adapts real health fixture", () => {
    const health = adaptHealth(healthFixture);
    expect(health.status).toBe("ok");
    expect(health.providers.agent).toBe("strands");
    expect(health.providers.vision).toBe("gemini");
  });

  it("adapts real running and done job fixtures", () => {
    const running = adaptJobStatus(jobRunningFixture);
    expect(running.status).toBe("running");
    expect(running.stage).toBe("queued");
    expect(running.recipe).toBeNull();

    const done = adaptJobStatus(jobDoneFixture);
    expect(done.status).toBe("done");
    expect(done.recipe?.name).toContain("Carrot Halwa");
    expect(done.recipe?.steps.length).toBeGreaterThanOrEqual(4);
    expect(done.recipe?.ingredients[0]?.quantity_kind).toBe("vague");
  });

  it("adapts real recipe fixture and tolerates unknown extra fields", () => {
    const recipe = adaptRecipe({ ...recipeFixture, extra_field: "ignored" });
    expect(recipe.job_id).toBe(recipeFixture.job_id);
    expect(recipe.intro?.length).toBeGreaterThan(0);
  });

  it("throws friendly error on malformed job payload", () => {
    expect(() => adaptJobStatus({ status: "bogus" })).toThrow(/Unexpected server response/);
  });

  it("validates video file extensions and size limits", () => {
    const badFile = new File(["hello"], "notes.txt", { type: "text/plain" });
    expect(validateVideoFile(badFile)).toMatch(/Unsupported file type/);

    const emptyFile = new File([], "clip.mp4", { type: "video/mp4" });
    expect(validateVideoFile(emptyFile)).toMatch(/empty/);

    const okFile = new File(["abc"], "clip.mp4", { type: "video/mp4" });
    expect(validateVideoFile(okFile)).toBeNull();

    const oversized = {
      name: "huge.mp4",
      size: MAX_UPLOAD_BYTES + 1,
    } as File;
    expect(validateVideoFile(oversized)).toMatch(/too large/);
  });

  it("extracts backend error message from 400 JSON", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify(err400Fixture), { status: 400 }),
    );
    await expect(fetchJob("4aa2cecb4c61")).rejects.toThrow(
      /Unsupported file type '\.txt'/,
    );
    vi.restoreAllMocks();
  });
});
