import { AlertTriangle, Cpu } from "lucide-react";
import { Badge } from "@/components/ui/badge";

interface ProvidersBannerProps {
  providers: Record<string, string>;
}

export function ProvidersBanner({ providers }: ProvidersBannerProps) {
  const entries = Object.entries(providers).filter(
    ([key]) => key !== "fallback_used",
  );
  const fallbackUsed = providers.fallback_used === "true";

  if (entries.length === 0) return null;

  return (
    <section
      aria-label="Active AI and storage providers"
      className="no-print flex flex-wrap items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3.5 py-2.5 text-xs shadow-[var(--shadow-sm)]"
    >
      <span className="inline-flex items-center gap-1.5 font-semibold text-[var(--ink-muted)]">
        <Cpu className="h-3.5 w-3.5 text-[var(--accent)]" aria-hidden="true" />
        Pipeline:
      </span>
      {entries.map(([key, value]) => {
        const isCloud = value === "aws" || value === "bedrock" || value === "s3" || value === "gemini" || value === "strands";
        return (
          <Badge
            key={key}
            variant={isCloud ? "default" : "secondary"}
            className="font-[var(--font-mono)] text-[11px]"
          >
            {key}: {value}
          </Badge>
        );
      })}
      {providers.vision === "local (stub)" && (
        <Badge variant="warn">No visual analysis</Badge>
      )}
      {fallbackUsed && (
        <Badge variant="warn" className="font-semibold">
          <AlertTriangle className="h-3 w-3" aria-hidden="true" />
          fallback_used: true
        </Badge>
      )}
    </section>
  );
}
