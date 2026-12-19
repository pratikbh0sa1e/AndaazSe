import { PrintRecipe } from "./PrintRecipe";
import { RecipeEditor } from "./RecipeEditor";
import { loadReview, saveReview, scaledRecipe } from "@/lib/reviewRecipe";
import { useRef, useState } from "react";
import {
  AlertTriangle,
  BookOpen,
  Check,
  Copy,
  Download,
  ExternalLink,
  Maximize2,
  Printer,
  Wrench,
} from "lucide-react";
import { getRecipeHtmlUrl } from "@/api";
import { CookMode } from "@/components/CookMode";
import { IngredientList } from "@/components/IngredientList";
import { ProvidersBanner } from "@/components/ProvidersBanner";
import { StepCard } from "@/components/StepCard";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useToast } from "@/components/ui/toast";
import { countUncertainties } from "@/hooks/useRecentRecipes";
import { recipeToPlainText } from "@/lib/formatRecipe";
import type { Recipe } from "@/types";

interface RecipeViewProps {
  recipe: Recipe;
  onReview?: (recipe: Recipe) => void;
  onReset: () => void;
}

export function RecipeView({ recipe: original, onReset, onReview }: RecipeViewProps) {
  const { pushToast } = useToast();
  const [base, setBase] = useState(() => loadReview(original));
  const [editing, setEditing] = useState(false);
  const [factor, setFactor] = useState(1);
  const [position, setPosition] = useState<number | null>(null);
  const video = useRef<HTMLVideoElement>(null);
  const recipe = scaledRecipe(base, factor);

  function persist(draft: Recipe | null) {
    try {
      saveReview(original, draft);
      onReview?.(draft ?? original);
      pushToast(draft ? "Changes saved in this browser" : "Original restored", "success");
    } catch {
      pushToast("Storage unavailable. Export JSON to keep this review.", "error");
    }
    setBase(draft ?? original);
    setEditing(false);
    setFactor(1);
    setStepFilter("all");
  }

  function seek(seconds: number) {
    setPosition(seconds);
    if (video.current) {
      if (video.current.readyState >= 1 || Number.isFinite(video.current.duration)) {
        video.current.currentTime = seconds;
      }
      video.current.scrollIntoView?.({ block: "center" });
    }
  }

  const [stepFilter, setStepFilter] = useState<"all" | "uncertain">("all");
  const [showOriginalPrimary, setShowOriginalPrimary] = useState(false);
  const [cookModeOpen, setCookModeOpen] = useState(false);
  const [copied, setCopied] = useState(false);

  const transcriptFlags = recipe.ingredients.flatMap(ingredient =>
    ingredient.uncertainties.filter(u => u.term === "unclear ingredient")
  ).length;
  const totalEstimates = countUncertainties(recipe) - transcriptFlags;
  const otherNotes = recipe.notes.filter(note => !note.startsWith("Review needed"));
  const uncertainStepsCount = recipe.steps.filter(
    (s) => s.uncertainties.length > 0,
  ).length;
  const visibleSteps =
    stepFilter === "uncertain"
      ? recipe.steps.filter((s) => s.uncertainties.length > 0)
      : recipe.steps;

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(recipeToPlainText(recipe));
      setCopied(true);
      pushToast("Recipe copied to clipboard", "success");
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      pushToast("Could not access clipboard", "error");
    }
  };

  const handleDownloadJson = () => {
    const blob = new Blob([JSON.stringify(recipe, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `andaaz-recipe-${recipe.job_id}.json`;
    a.click();
    URL.revokeObjectURL(url);
    pushToast("Downloaded recipe.json", "success");
  };

  return (
    <>
    <PrintRecipe recipe={recipe} />
    <div className="no-print space-y-6">
      <ProvidersBanner providers={recipe.providers} />
      {recipe.notes.filter(note => note.startsWith("Review needed")).map(note => (
        <p key={note} role="status" className="rounded-lg border p-3 font-medium">{note}</p>
      ))}

      <Card className="p-6 sm:p-8">
        <div className="flex flex-col gap-5 lg:flex-row lg:items-start lg:justify-between">
          <div className="space-y-2.5">
            <div className="flex flex-wrap items-center gap-2">
              {recipe.servings && (
                <Badge variant="secondary">{recipe.servings}</Badge>
              )}
              <Badge variant="default">
                {recipe.steps.length} steps
              </Badge>
              <Badge variant="warn">
                <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
                <span>
                  {totalEstimates} estimates Dadi left to your judgement
                  {transcriptFlags > 0 && ` · ${transcriptFlags} ingredient checks`}
                </span>
              </Badge>
            </div>
            <h1 className="font-[var(--font-heading)] text-2xl font-extrabold tracking-tight text-[var(--ink)] sm:text-3xl">
              {recipe.name}
            </h1>
            {recipe.intro && recipe.intro.length > 0 && (
              <p className="max-w-2xl text-sm leading-relaxed text-[var(--ink-muted)] sm:text-base">
                {recipe.intro[0]}
              </p>
            )}
          </div>

          <div className="no-print flex flex-wrap items-center gap-2">
            <Button
              variant="default"
              size="lg"
              onClick={() => setCookModeOpen(true)}
              disabled={recipe.steps.length === 0}
            >
              <Maximize2 className="h-4 w-4" aria-hidden="true" />
              <span>Cook Mode</span>
            </Button>
            <Button variant="outline" size="sm" onClick={() => void handleCopy()}>
              {copied ? (
                <Check className="h-3.5 w-3.5" aria-hidden="true" />
              ) : (
                <Copy className="h-3.5 w-3.5" aria-hidden="true" />
              )}
              <span>{copied ? "Copied" : "Copy"}</span>
            </Button>
            <Button variant="outline" size="sm" onClick={() => window.print()}>
              <Printer className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Print / Save PDF</span>
            </Button>
            <Button variant="outline" size="sm" onClick={handleDownloadJson}>
              <Download className="h-3.5 w-3.5" aria-hidden="true" />
              <span>JSON</span>
            </Button>
            <Button variant="outline" size="sm" asChild>
              <a
                href={getRecipeHtmlUrl(recipe.job_id)}
                target="_blank"
                rel="noopener noreferrer"
              >
                <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Original HTML</span>
              </a>
            </Button>
          </div>
        </div>
      </Card>

      <div className="no-print flex flex-wrap items-center gap-3">
        <Button size="sm" variant="secondary" onClick={() => { setEditing(true); setFactor(1); }} disabled={editing}>
          Review &amp; edit
        </Button>
        {base !== original && !editing && <Button size="sm" variant="ghost"
          onClick={() => persist(null)}>Restore original</Button>}
        <label className="flex items-center gap-2 text-sm font-medium">Batch size
          <select value={factor} disabled={editing} onChange={e => setFactor(Number(e.target.value))}
            className="rounded-lg border bg-[var(--surface)] px-3 py-2">
            {[0.5, 1, 1.5, 2, 3, 4].map(n => <option value={n} key={n}>{n}×</option>)}
          </select>
        </label>
        <span className="text-xs text-[var(--ink-muted)]">Only recognized exact quantities scale. Steps stay at original amounts.</span>
      </div>
      {position !== null && (
        <Card className="no-print p-4">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="font-semibold">Source video</h2>
            <Button variant="outline" size="sm" onClick={() => setPosition(null)}>Close video</Button>
          </div>
          <video ref={video} controls playsInline preload="metadata" className="mx-auto max-h-[55vh] w-full rounded-xl bg-black"
            src={`/api/jobs/${encodeURIComponent(recipe.job_id)}/source`}
            onLoadedMetadata={e => seek(Math.min(position, e.currentTarget.duration))}
            onError={() => pushToast("Original media unavailable or unsupported by this browser.", "error")} />
        </Card>
      )}
      {editing && <RecipeEditor onSeek={seek} recipe={base} onSave={persist} onCancel={() => setEditing(false)} />}

      <div className="grid gap-6 lg:grid-cols-12 lg:items-start">
        <aside className="space-y-6 lg:col-span-4">
          <IngredientList ingredients={recipe.ingredients} />

          {recipe.tools.length > 0 && (
            <Card className="print-break-inside-avoid">
              <CardHeader className="pb-3">
                <CardTitle className="flex items-center gap-2 text-base">
                  <Wrench className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
                  <span>Tools</span>
                </CardTitle>
              </CardHeader>
              <CardContent className="flex flex-wrap gap-1.5">
                {recipe.tools.map((tool, idx) => (
                  <Badge key={`${tool}-${idx}`} variant="secondary">
                    {tool}
                  </Badge>
                ))}
              </CardContent>
            </Card>
          )}

          {otherNotes.length > 0 && (
            <Card className="print-break-inside-avoid">
              <CardHeader className="pb-3">
                <CardTitle className="flex items-center gap-2 text-base">
                  <BookOpen className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
                  <span>Dadi&apos;s Notes</span>
                </CardTitle>
              </CardHeader>
              <CardContent>
                <ul className="list-disc space-y-1.5 pl-4 text-sm text-[var(--ink-muted)]">
                  {otherNotes.map((note, idx) => (
                    <li key={idx}>{note}</li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          )}
        </aside>

        <section aria-labelledby="steps-heading" className="space-y-4 lg:col-span-8">
          <div className="no-print flex flex-wrap items-center justify-between gap-3">
            <h2
              id="steps-heading"
              className="font-[var(--font-heading)] text-xl font-extrabold text-[var(--ink)]"
            >
              Steps
            </h2>

            <div className="flex flex-wrap items-center gap-2">
              <Tabs
                value={stepFilter}
                onValueChange={(v) =>
                  setStepFilter(v === "uncertain" ? "uncertain" : "all")
                }
              >
                <TabsList>
                  <TabsTrigger value="all">
                    All ({recipe.steps.length})
                  </TabsTrigger>
                  <TabsTrigger value="uncertain">
                    Dadi&apos;s estimates ({uncertainStepsCount})
                  </TabsTrigger>
                </TabsList>
              </Tabs>

              <Button
                variant={showOriginalPrimary ? "default" : "outline"}
                size="sm"
                onClick={() => setShowOriginalPrimary((prev) => !prev)}
                aria-pressed={showOriginalPrimary}
              >
                {showOriginalPrimary
                  ? "Showing Dadi's words"
                  : "Show Dadi's original words"}
              </Button>
            </div>
          </div>

          {visibleSteps.length === 0 ? (
            <Card className="p-6 text-center text-sm text-[var(--ink-muted)]">
              No steps match this filter.{" "}
              <button
                type="button"
                onClick={() => setStepFilter("all")}
                className="font-semibold text-[var(--accent)] underline cursor-pointer"
              >
                Show all steps
              </button>
            </Card>
          ) : (
            <div className="space-y-4">
              {visibleSteps.map((step) => (
                <StepCard
                  key={step.step_number}
                  step={step}
                  showOriginalPrimary={showOriginalPrimary}
                  onSeek={seek}
                />
              ))}
            </div>
          )}

          <div className="no-print pt-2">
            <Button variant="outline" onClick={onReset}>
              Try another video
            </Button>
          </div>
        </section>
      </div>

      {cookModeOpen && (
        <CookMode
          recipeName={recipe.name}
          steps={recipe.steps}
          onClose={() => setCookModeOpen(false)}
        />
      )}
    </div>
    </>
  );
}
