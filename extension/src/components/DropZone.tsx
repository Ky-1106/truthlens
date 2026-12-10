import { useRef, useState } from "react";
import { ACCEPT_ATTR, SIZE_LIMITS_MB } from "../services/validation";

interface Props {
  onFile: (file: File) => void;
  disabled?: boolean;
}

export function DropZone({ onFile, disabled }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);

  const pick = (files: FileList | null) => {
    const file = files?.[0];
    if (file) onFile(file);
  };

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        if (!disabled) setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragging(false);
        if (!disabled) pick(e.dataTransfer.files);
      }}
      className={`rounded-lg border-2 border-dashed p-5 text-center transition-colors ${
        dragging ? "border-accent bg-accent/10" : "border-line bg-surface"
      } ${disabled ? "opacity-60" : ""}`}
    >
      <p className="text-sm">Drag and drop a file here, or</p>
      <button
        type="button"
        disabled={disabled}
        onClick={() => input.current?.click()}
        className="mt-2 rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-bg transition-opacity hover:opacity-90 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 focus-visible:ring-offset-bg disabled:cursor-not-allowed"
      >
        Choose file
      </button>
      <input
        ref={input}
        type="file"
        accept={ACCEPT_ATTR}
        aria-label="Media file"
        className="sr-only"
        disabled={disabled}
        onChange={(e) => {
          pick(e.target.files);
          e.target.value = ""; // allow re-selecting the same file
        }}
      />
      <p className="mt-3 text-[11px] leading-relaxed text-muted">
        Images: JPEG, PNG, WEBP (up to {SIZE_LIMITS_MB.image} MB)
        <br />
        Videos: MP4, WEBM (up to {SIZE_LIMITS_MB.video} MB) · PDF (up to {SIZE_LIMITS_MB.pdf} MB)
      </p>
    </div>
  );
}
