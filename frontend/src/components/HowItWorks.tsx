import { Eye, Mic, Scale } from "lucide-react";
import SpotlightCard from "@/components/SpotlightCard";
import type { Theme } from "@/hooks/useTheme";

const STEPS = [
  {
    icon: Mic,
    title: "1. Hinglish Speech",
    desc: "Transcribes Dadi's Hindi-English commentary with word-level timestamps, keeping her exact phrasing.",
  },
  {
    icon: Eye,
    title: "2. Visual Evidence",
    desc: "Analyses cooking frames to capture sensory cues like colour changes, simmering, and utensil context.",
  },
  {
    icon: Scale,
    title: "3. Honest Estimates",
    desc: "Flags vague terms like “thoda sa” or “andaza se” as Dadi's estimate — never inventing gram/ml numbers.",
  },
];

export function HowItWorks({ theme }: { theme: Theme }) {
  return (
    <section aria-labelledby="how-it-works-title" className="space-y-4">
      <h2
        id="how-it-works-title"
        className="font-[var(--font-heading)] text-base font-bold uppercase tracking-wider text-[var(--ink-muted)]"
      >
        How it works
      </h2>
      <div className="grid gap-4 sm:grid-cols-3">
        {STEPS.map((item) => {
          const Icon = item.icon;
          return (
            <SpotlightCard
              key={item.title}
              theme={theme}
              spotlightColor={theme === "dark" ? "#fb923c" : "#c2410c"}
              intensity={0.12}
              className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-5 shadow-[var(--shadow-sm)]"
            >
              <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-xl bg-[var(--accent-soft)] text-[var(--accent)]">
                <Icon className="h-5 w-5" aria-hidden="true" />
              </div>
              <h3 className="font-[var(--font-heading)] text-base font-bold text-[var(--ink)]">
                {item.title}
              </h3>
              <p className="mt-1.5 text-sm leading-relaxed text-[var(--ink-muted)]">
                {item.desc}
              </p>
            </SpotlightCard>
          );
        })}
      </div>
    </section>
  );
}
