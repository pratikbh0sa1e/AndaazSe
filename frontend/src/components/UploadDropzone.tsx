import { useRef, useState } from "react";

interface UploadDropzoneProps {
  onUpload: (file: File) => void;
  uploading: boolean;
}

export function UploadDropzone({ onUpload, uploading }: UploadDropzoneProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragActive, setDragActive] = useState(false);

  const handleFiles = (files: FileList | null) => {
    const file = files?.[0];
    if (file && !uploading) {
      onUpload(file);
    }
  };

  return (
    <div
      className="card dropzone"
      role="button"
      tabIndex={0}
      onClick={() => inputRef.current?.click()}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") inputRef.current?.click();
      }}
      onDragOver={(e) => {
        e.preventDefault();
        setDragActive(true);
      }}
      onDragLeave={() => setDragActive(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragActive(false);
        handleFiles(e.dataTransfer.files);
      }}
      aria-label="Upload Dadi's cooking video"
    >
      <input
        ref={inputRef}
        type="file"
        accept=".mp4,.mov,.mkv,.webm,.wav"
        hidden
        onChange={(e) => handleFiles(e.target.files)}
      />
      <h2>{dragActive ? "Drop video here" : "Upload Dadi's Cooking Video"}</h2>
      <p>
        Drop a Hinglish recipe clip (.mp4, .mov, .mkv, .webm, .wav) or click to choose a file.
      </p>
      <button type="button" className="btn" disabled={uploading}>
        {uploading ? "Uploading..." : "Choose Video"}
      </button>
    </div>
  );
}
