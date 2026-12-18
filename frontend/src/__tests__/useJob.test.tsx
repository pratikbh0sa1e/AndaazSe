import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";
import * as api from "../api";
import { POLL_INTERVAL_MS, useJob } from "../hooks/useJob";

describe("useJob", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("stops polling when job status becomes done", async () => {
    const fetchSpy = vi
      .spyOn(api, "fetchJob")
      .mockResolvedValueOnce({
        job_id: "j1",
        status: "running",
        stage: "stt",
        recipe: null,
        error: null,
      })
      .mockResolvedValueOnce({
        job_id: "j1",
        status: "done",
        stage: "done",
        recipe: {
          name: "Halwa",
          servings: "4",
          ingredients: [],
          tools: [],
          steps: [],
          notes: [],
          generated_at: "2026-12-18T00:00:00Z",
          providers: { stt: "local" },
          job_id: "j1",
        },
        error: null,
      });

    const { result } = renderHook(() => useJob("j1"));

    await act(async () => {
      await Promise.resolve();
    });
    expect(fetchSpy).toHaveBeenCalledTimes(1);
    expect(result.current.job?.status).toBe("running");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS);
    });
    expect(fetchSpy).toHaveBeenCalledTimes(2);
    expect(result.current.job?.status).toBe("done");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS * 3);
    });
    expect(fetchSpy).toHaveBeenCalledTimes(2);
  });

  it("stops polling when job status becomes failed", async () => {
    const fetchSpy = vi.spyOn(api, "fetchJob").mockResolvedValueOnce({
      job_id: "j2",
      status: "failed",
      stage: "vision",
      recipe: null,
      error: "Vision failed",
    });

    const { result } = renderHook(() => useJob("j2"));

    await act(async () => {
      await Promise.resolve();
    });
    expect(fetchSpy).toHaveBeenCalledTimes(1);
    expect(result.current.job?.status).toBe("failed");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS * 3);
    });
    expect(fetchSpy).toHaveBeenCalledTimes(1);
  });
});
