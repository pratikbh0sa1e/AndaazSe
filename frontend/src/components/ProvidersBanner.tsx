interface ProvidersBannerProps {
  providers: Record<string, string>;
}

export function ProvidersBanner({ providers }: ProvidersBannerProps) {
  const entries = Object.entries(providers);
  const noVisual = providers.vision === "local";

  return (
    <div>
      <div className="banner" aria-label="Active providers">
        <strong>Providers:</strong>
        {entries.map(([key, value]) => {
          const isAws = value === "aws" || value === "s3" || value === "bedrock" || value === "strands";
          const isFallback = key === "fallback_used" && value === "true";
          const cls = isFallback ? "fallback" : isAws ? "aws" : "";
          return (
            <span key={key} className={`prov-pill ${cls}`}>
              {key}: {value}
            </span>
          );
        })}
      </div>
      {noVisual && (
        <div className="notice">no visual analysis (local mode)</div>
      )}
    </div>
  );
}
