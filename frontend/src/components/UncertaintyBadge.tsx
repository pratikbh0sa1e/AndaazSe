import type { Uncertainty } from "../types";

interface UncertaintyBadgeProps {
  uncertainty: Uncertainty;
}

export function UncertaintyBadge({ uncertainty }: UncertaintyBadgeProps) {
  return (
    <span className="badge-estimate">
      <strong>
        Dadi&apos;s estimate: &ldquo;{uncertainty.term}&rdquo; ({uncertainty.confidence})
      </strong>
      {uncertainty.interpretation && <span>Estimate: {uncertainty.interpretation}</span>}
      {uncertainty.evidence && <span>Evidence: {uncertainty.evidence}</span>}
    </span>
  );
}
