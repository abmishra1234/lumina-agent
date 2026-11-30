import { Camera, ImagePlus, Upload, UserRound } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { CameraCapture } from "./CameraCapture";
import { Button } from "./ui";

/** Take a photo with the camera now, or upload one you've already taken. */
export function PhotoPicker({ label, hint, file, onFile, guide, badge, cameraTitle }: {
  label: string;
  hint?: string;
  file: File | null;
  onFile: (f: File | null) => void;
  guide: "face" | "body";
  badge?: string;
  cameraTitle?: string;
}) {
  const [camera, setCamera] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const url = useMemo(() => (file ? URL.createObjectURL(file) : null), [file]);
  useEffect(() => () => { if (url) URL.revokeObjectURL(url); }, [url]);
  const taken = file ? new Date(file.lastModified).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : null;
  return (
    <div className="text-sm">
      <p className="mb-1.5 text-haze">{label}</p>
      <div className="flex items-center gap-4 rounded-2xl border border-paper/10 bg-dusk-950/50 p-3">
        {url ? <img src={url} alt={label} className="size-20 shrink-0 rounded-xl object-cover" />
          : <span className="grid size-20 shrink-0 place-items-center rounded-xl bg-sun/10 text-sun">{guide === "face" ? <UserRound size={28} /> : <ImagePlus size={28} />}</span>}
        <div className="min-w-0 flex-1 space-y-2">
          {file && <p className="truncate">{badge ?? file.name}{taken && <span className="text-haze"> · {taken}</span>}</p>}
          <div className="flex flex-wrap gap-2">
            <Button type="button" variant={file ? "ghost" : "sun"} className="px-3 py-2" onClick={() => setCamera(true)}>
              <Camera size={16} /> {file ? "Retake" : guide === "face" ? "Take today's selfie" : "Take a photo now"}
            </Button>
            <Button type="button" className="px-3 py-2" onClick={() => input.current?.click()}><Upload size={16} /> {file ? "Upload another" : "Upload"}</Button>
            {file && <Button type="button" variant="quiet" className="px-3 py-2" onClick={() => onFile(null)}>Remove</Button>}
          </div>
        </div>
      </div>
      {hint && <p className="mt-1 text-xs text-haze/80">{hint}</p>}
      <input ref={input} type="file" accept="image/jpeg,image/png,image/webp,image/heic,image/heif" className="sr-only" tabIndex={-1}
        onChange={(e) => { const f = e.target.files?.[0]; if (f) onFile(f); e.target.value = ""; }} />
      <CameraCapture open={camera} onClose={() => setCamera(false)} onCapture={onFile} guide={guide} facing="user"
        title={cameraTitle ?? (guide === "face" ? "Today's selfie" : "Today's photo")} />
    </div>
  );
}
