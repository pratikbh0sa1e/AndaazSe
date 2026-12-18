import type { RecipeStep } from "../types";
import { UncertaintyBadge } from "./UncertaintyBadge";

interface StepCardProps {
  step: RecipeStep;
  visualNote?: string;
}

export function StepCard({ step, visualNote }: StepCardProps) {
  const timeRange =
    step.start !== null
      ? `${step.start.toFixed(1)}s${step.end !== null ? ` - ${step.end.toFixed(1)}s` : ""}`
      : null;

  return (
    <article className="step-item">
      <div className="title-bar" style={{ marginBottom: "0.35rem" }}>
        <strong>Step {step.step_number}</strong>
        {timeRange && <span className="subtitle">{timeRange}</span>}
      </div>

      <p>{step.instruction}</p>

      {step.spoken && (
        <details>
          <summary>Original spoken quote (Dadi)</summary>
          <blockquote className="spoken-box">&ldquo;{step.spoken}&rdquo;</blockquote>
        </details>
      )}

      {visualNote && <p className="subtitle">Visual: {visualNote}</p>}

      {step.cues.length > 0 && (
        <div>
          {step.cues.map((cue, idx) => (
            <span key={`${cue}-${idx}`} className="cue-pill">
              Cue: {cue}
            </span>
          ))}
        </div>
      )}

      {step.uncertainties.length > 0 && (
        <div>
          {step.uncertainties.map((unc, idx) => (
            <UncertaintyBadge key={`${unc.term}-${idx}`} uncertainty={unc} />
          ))}
        </div>
      )}
    </article>
  );
}
