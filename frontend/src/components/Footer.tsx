interface FooterProps {
  jobId: string;
  generatedAt: string;
}

export function Footer({ jobId, generatedAt }: FooterProps) {
  return (
    <footer className="footer">
      <span>
        Job ID: <code>{jobId}</code> &middot; Generated {generatedAt}
      </span>
      <span>
        <a href={`/api/recipes/${encodeURIComponent(jobId)}/html`} target="_blank" rel="noreferrer">
          Open standalone recipe.html
        </a>{" "}
        &middot;{" "}
        <a href={`/api/recipes/${encodeURIComponent(jobId)}`} target="_blank" rel="noreferrer">
          JSON
        </a>
      </span>
    </footer>
  );
}
