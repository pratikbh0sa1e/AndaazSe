import { useState } from "react";
import { uploadVideo } from "./api";
import { RecipeView } from "./components/RecipeView";
import { StageStepper } from "./components/StageStepper";
import { UploadDropzone } from "./components/UploadDropzone";
import { useJob } from "./hooks/useJob";

export function App() {
  const [jobId, setJobId] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const { job, pollError } = useJob(jobId);

  const handleUpload = async (file: File) => {
    setUploading(true);
    setUploadError(null);
    try {
      const id = await uploadVideo(file);
      setJobId(id);
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : "Could not upload video.");
    } finally {
      setUploading(false);
    }
  };

  const resetAll = () => {
    setJobId(null);
    setUploadError(null);
  };

  const activeError = uploadError ?? pollError ?? (job?.status === "failed" ? job.error : null);

  return (
    <div className="page">
      <header className="title-bar">
        <div>
          <h1>Andaaz Se</h1>
          <p className="subtitle">
            Dadi&apos;s Hinglish cooking recipes &mdash; honest uncertainty, never invented numbers.
          </p>
        </div>
      </header>

      {activeError && (
        <div className="card error-box" role="alert">
          <h2>Something went wrong</h2>
          <p>{activeError}</p>
          <button type="button" className="btn" onClick={resetAll}>
            Try another video
          </button>
        </div>
      )}

      {!jobId && !activeError && (
        <UploadDropzone onUpload={(f) => void handleUpload(f)} uploading={uploading} />
      )}

      {jobId && !activeError && (!job || (job.status !== "done" && job.status !== "failed")) && (
        <StageStepper stage={job?.stage ?? "queued"} />
      )}

      {job?.status === "done" && job.recipe && (
        <RecipeView recipe={job.recipe} onReset={resetAll} />
      )}
    </div>
  );
}

export default App;
