import { Terminal } from "lucide-react";

interface FooterProps {
  jobId: string | null;
  providers?: Record<string, string>;
  generatedAt?: string;
}

export function Footer({ jobId, providers, generatedAt }: FooterProps) {
  const providerSummary = providers
    ? Object.entries(providers)
        .map(([k, v]) => `${k}=${v}`)
        .join(" · ")
    : null;

  return (
    <footer className="mt-12 border-t border-[var(--border)] py-6 text-xs text-[var(--ink-muted)]">
      <div className="mx-auto flex max-w-5xl flex-col gap-2 px-4 sm:flex-row sm:items-center sm:justify-between sm:px-6">
        <div className="flex flex-wrap items-center gap-2">
          <Terminal className="h-3.5 w-3.5 text-[var(--accent)]" aria-hidden="true" />
          <span>Andaaz Se</span>
          {jobId && (
            <>
              <span aria-hidden="true">·</span>
              <span>
                Job ID:{" "}
                <code className="rounded bg-[var(--surface-muted)] px-1.5 py-0.5 font-[var(--font-mono)] text-[var(--ink)]">
                  {jobId}
                </code>
              </span>
            </>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2 font-[var(--font-mono)] text-[11px]">
          {providerSummary && <span>{providerSummary}</span>}
          {generatedAt && <span>· {generatedAt}</span>}
        </div>
      </div>
    </footer>
  );
}
