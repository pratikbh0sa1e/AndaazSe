interface StageStepperProps {
  stage: string;
}

const STAGES = [
  { key: "transcribe", label: "1. Transcribing" },
  { key: "vision", label: "2. Analysing frames" },
  { key: "recipe", label: "3. Writing recipe" },
] as const;

function resolveStageIndex(stage: string): number {
  if (stage === "stt" || stage === "queued") return 0;
  if (stage === "frames" || stage === "vision") return 1;
  if (stage === "agent" || stage === "recipe") return 2;
  if (stage === "done") return 3;
  return 0;
}

export function StageStepper({ stage }: StageStepperProps) {
  const activeIndex = resolveStageIndex(stage);

  return (
    <section className="card" aria-label="Processing progress">
      <h2>Working on Dadi&apos;s recipe...</h2>
      <div className="stepper">
        {STAGES.map((item, idx) => {
          const stateClass =
            idx < activeIndex ? "done" : idx === activeIndex ? "active" : "";
          return (
            <div key={item.key} className={`step-pill ${stateClass}`}>
              {item.label}
            </div>
          );
        })}
      </div>
    </section>
  );
}
