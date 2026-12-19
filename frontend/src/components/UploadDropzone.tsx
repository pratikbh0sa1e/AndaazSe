import { useRef, useState } from "react";
import { Film, UploadCloud } from "lucide-react";
import { ALLOWED_EXTENSIONS, MAX_UPLOAD_MB, validateVideoFile } from "@/api";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

interface UploadDropzoneProps {
  onFileSelected: (file: File) => void;
  disabled: boolean;
  uploadProgress: number | null;
  errorMessage: string | null;
}

export function UploadDropzone({
  onFileSelected,
  disabled,
  uploadProgress,
  errorMessage,
}: UploadDropzoneProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);

  const handleFile = (file: File | undefined) => {
    if (!file || disabled) return;
    const validationError = validateVideoFile(file);
    if (validationError) {
      setLocalError(validationError);
      return;
    }
    setLocalError(null);
    onFileSelected(file);
  };

  const displayError = localError ?? errorMessage;

  return (
    <div className="space-y-3">
      <div
        role="button"
        tabIndex={disabled ? -1 : 0}
        aria-disabled={disabled}
        aria-label="Upload a cooking video. Press Enter or Space to choose a file, or drag and drop."
        onClick={() => !disabled && inputRef.current?.click()}
        onKeyDown={(e) => {
          if (!disabled && (e.key === "Enter" || e.key === " ")) {
            e.preventDefault();
            inputRef.current?.click();
          }
        }}
        onDragOver={(e) => {
          e.preventDefault();
          if (!disabled) setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          handleFile(e.dataTransfer.files[0]);
        }}
        className={cn(
          "group relative flex cursor-pointer flex-col items-center justify-center gap-3 rounded-2xl border-2 border-dashed p-8 text-center transition-all duration-200 sm:p-10",
          dragging
            ? "border-[var(--accent)] bg-[var(--accent-soft)]/50 scale-[1.01]"
            : "border-[var(--border)] bg-[var(--surface)] hover:border-[var(--accent)]/60 hover:bg-[var(--surface-muted)]/40",
          disabled && "cursor-not-allowed opacity-70",
        )}
      >
        <input
          ref={inputRef}
          type="file"
          accept={ALLOWED_EXTENSIONS.join(",")}
          className="sr-only"
          disabled={disabled}
          onChange={(e) => {
            handleFile(e.target.files?.[0]);
            e.target.value = "";
          }}
        />

        <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-[var(--accent-soft)] text-[var(--accent)] transition-transform duration-200 group-hover:scale-105">
          {uploadProgress !== null ? (
            <Film className="h-7 w-7 animate-pulse" aria-hidden="true" />
          ) : (
            <UploadCloud className="h-7 w-7" aria-hidden="true" />
          )}
        </div>

        <div className="space-y-1">
          <p className="font-[var(--font-heading)] text-lg font-bold text-[var(--ink)]">
            {uploadProgress !== null
              ? `Uploading video… ${uploadProgress}%`
              : "Drop Dadi's cooking video here"}
          </p>
          <p className="text-sm text-[var(--ink-muted)]">
            {ALLOWED_EXTENSIONS.join(" · ")} — up to {MAX_UPLOAD_MB} MB
          </p>
        </div>

        {uploadProgress !== null ? (
          <div
            className="mt-1 h-2 w-full max-w-xs overflow-hidden rounded-full bg-[var(--surface-muted)]"
            role="progressbar"
            aria-valuenow={uploadProgress}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-label="Video upload progress"
          >
            <div
              className="h-full rounded-full bg-[var(--accent)] transition-all duration-150"
              style={{ width: `${uploadProgress}%` }}
            />
          </div>
        ) : (
          <Button type="button" variant="default" size="lg" className="mt-1 pointer-events-none">
            Choose video file
          </Button>
        )}
      </div>

      {displayError && (
        <div
          role="alert"
          className="rounded-xl border border-[var(--danger-border)] bg-[var(--danger-bg)] px-4 py-3 text-sm font-medium text-[var(--danger-text)]"
        >
          {displayError}
        </div>
      )}
    </div>
  );
}
