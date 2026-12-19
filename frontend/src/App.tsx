import { lazy, Suspense, useEffect, useState } from "react";
import { cancelJob, fetchHealth, fetchRecipe, uploadVideo } from "@/api";
import { AppHeader } from "@/components/AppHeader";
import { Footer } from "@/components/Footer";
import { HowItWorks } from "@/components/HowItWorks";
import { ProvidersBanner } from "@/components/ProvidersBanner";
import { RecentRecipes } from "@/components/RecentRecipes";
import { RecipeView } from "@/components/RecipeView";
import { StageStepper } from "@/components/StageStepper";
import { UploadDropzone } from "@/components/UploadDropzone";
import { ToastProvider, useToast } from "@/components/ui/toast";
import { TooltipProvider } from "@/components/ui/tooltip";
import { useJob } from "@/hooks/useJob";
import { useRecentRecipes } from "@/hooks/useRecentRecipes";
import { useTheme } from "@/hooks/useTheme";
import type { Recipe } from "@/types";

const AmbientBackdrop = lazy(() => import("@/components/AmbientBackdrop"));
const BlurText = lazy(() => import("@/components/BlurText"));

function AndaazAppContent() {
  const { theme, toggleTheme } = useTheme();
  const { pushToast } = useToast();
  const { recent, addRecent, clearRecent } = useRecentRecipes();

  const [jobId, setJobId] = useState<string | null>(() => {
    try { return sessionStorage.getItem("andaaz.activeJob"); } catch { return null; }
  });
  const [selectedRecipe, setSelectedRecipe] = useState<Recipe | null>(null);
  const [loadingRecentId, setLoadingRecentId] = useState<string | null>(null);
  const [language, setLanguage] = useState("");
  const [uploadProgress, setUploadProgress] = useState<number | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [healthProviders, setHealthProviders] = useState<Record<string, string>>({});

  const { job, pollError, retryPolling, isSlow } = useJob(jobId);
  const activeRecipe = selectedRecipe ?? job?.recipe ?? null;

  useEffect(() => {
    fetchHealth()
      .then((h) => setHealthProviders(h.providers))
      .catch(() => {
        // Health endpoint unavailable; banner stays hidden until job completes.
      });
  }, []);

  useEffect(() => {
    if (job?.status === "done" && job.recipe) {
      addRecent(job.recipe);
    }
  }, [job, addRecent]);

  const handleFileSelected = async (file: File) => {
    setUploadError(null);
    setSelectedRecipe(null);
    setUploadProgress(0);
    try {
      const id = await uploadVideo(file, (pct) => setUploadProgress(pct), language);
      setJobId(id);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Upload failed.";
      setUploadError(msg);
      pushToast(msg, "error");
    } finally {
      setUploadProgress(null);
    }
  };

  const handleSelectRecent = async (id: string) => {
    setLoadingRecentId(id);
    try {
      const recipe = await fetchRecipe(id);
      setJobId(null);
      setSelectedRecipe(recipe);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Could not load saved recipe.";
      pushToast(msg, "error");
    } finally {
      setLoadingRecentId(null);
    }
  };

  const handleReset = () => {
    setJobId(null);
    setSelectedRecipe(null);
    setUploadProgress(null);
    setUploadError(null);
  };

  useEffect(() => {
    try {
      if (jobId && !activeRecipe && job?.status !== "failed") {
        sessionStorage.setItem("andaaz.activeJob", jobId);
      } else {
        sessionStorage.removeItem("andaaz.activeJob");
      }
    } catch { /* Session storage may be disabled. */ }
  }, [jobId, activeRecipe, job?.status]);

  const handleCancel = async () => {
    if (jobId && job?.status !== "failed") {
      try {
        const result = await cancelJob(jobId);
        if (result.status === "done") {
          retryPolling();
          return;
        }
        pushToast("Cancellation recorded. The current operation may finish first.", "success");
      } catch (error) {
        pushToast(error instanceof Error ? error.message : "Could not cancel job", "error");
        return;
      }
    }
    handleReset();
  };

  const failureMessage =
    job?.status === "failed"
      ? (job.error ?? "Pipeline failed.")
      : pollError;

  const isProcessing = Boolean(jobId) && !activeRecipe;

  return (
    <div className="relative flex min-h-screen flex-col">
      <Suspense fallback={null}>
        <AmbientBackdrop />
      </Suspense>

      <AppHeader
        theme={theme}
        onToggleTheme={toggleTheme}
        showReset={Boolean(activeRecipe) || Boolean(pollError)}
        onReset={handleReset}
      />

      <main className="mx-auto w-full max-w-5xl flex-1 px-4 py-8 sm:px-6 sm:py-10">
        {activeRecipe ? (
          <RecipeView key={activeRecipe.job_id} recipe={activeRecipe} onReset={handleReset} onReview={addRecent} />
        ) : isProcessing && jobId ? (
          <StageStepper
            jobId={jobId}
            stage={job?.stage ?? "queued"}
            status={job?.status}
            errorMessage={failureMessage}
            onCancel={handleCancel}
            isSlow={isSlow}
            onRetryPolling={retryPolling}
          />
        ) : (
          <div className="space-y-8">
            <section className="space-y-4">
              <ProvidersBanner providers={healthProviders} />
              <div className="space-y-2 pt-2">
                <h1 className="font-[var(--font-heading)] text-[clamp(1.85rem,3.5vw,2.75rem)] font-extrabold leading-tight tracking-tight text-[var(--ink)]">
                  <Suspense fallback="Turn Dadi's cooking videos into honest recipes">
                    <BlurText
                      text="Turn Dadi's cooking videos into honest recipes"
                      delay={45}
                      animateBy="words"
                      direction="bottom"
                      trigger="load"
                    />
                  </Suspense>
                </h1>
                <p className="max-w-2xl text-base text-[var(--ink-muted)] sm:text-lg">
                  Upload a Hinglish cooking clip. We transcribe Dadi&apos;s instructions, analyse cooking frames, and{" "}
                  <strong className="font-semibold text-[var(--ink)]">
                    preserve vague quantities
                  </strong>{" "}
                  like <em>&ldquo;thoda sa&rdquo;</em> and <em>&ldquo;andaza se&rdquo;</em> instead of inventing numbers.
                </p>
              </div>
            </section>

            {healthProviders.agent === "local" && healthProviders.llm === "local" && (
              <label className="flex flex-wrap items-center justify-center gap-3 text-sm font-medium">
                Instruction language
                <select className="rounded-lg border bg-[var(--surface)] p-2" value={language}
                  disabled={uploadProgress !== null} onChange={e => setLanguage(e.target.value)}>
                  <option value="">Server default</option>
                  {["English", "Hindi", "Hinglish"].map(lang =>
                    <option value={lang} key={lang}>{lang} · local Ollama</option>)}
                </select>
              </label>
            )}
            <UploadDropzone
              onFileSelected={(f) => void handleFileSelected(f)}
              disabled={uploadProgress !== null}
              uploadProgress={uploadProgress}
              errorMessage={uploadError}
            />

            <HowItWorks theme={theme} />

            <RecentRecipes
              items={recent}
              onSelect={(id) => void handleSelectRecent(id)}
              onClear={clearRecent}
              loadingId={loadingRecentId}
            />
          </div>
        )}
      </main>

      <Footer
        jobId={activeRecipe?.job_id ?? jobId}
        providers={activeRecipe?.providers ?? healthProviders}
        generatedAt={activeRecipe?.generated_at}
      />
    </div>
  );
}

export function App() {
  return (
    <TooltipProvider>
      <ToastProvider>
        <AndaazAppContent />
      </ToastProvider>
    </TooltipProvider>
  );
}

export default App;
