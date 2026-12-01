import { Camera, ImagePlus, UserRound } from "lucide-react";
import { useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { CameraCapture, type CaptureInfo } from "./CameraCapture";
import { cx } from "./ui";

type Facing = "user" | "environment";

const ACCEPT = "image/jpeg,image/png,image/webp,image/heic,image/heif";

/** Live camera needs getUserMedia, which browsers only expose on HTTPS or localhost. */
const liveCameraAvailable = () => typeof navigator !== "undefined" && !!navigator.mediaDevices?.getUserMedia && window.isSecureContext;

export function Dropzone({ onFile, children, compact, backgrounds }: {
  onFile: (f: File, info?: CaptureInfo) => void;
  children?: ReactNode;
  compact?: boolean;
  /** Offer live virtual backgrounds in the camera. */
  backgrounds?: boolean;
}) {
  const [over, setOver] = useState(false);
  const [camera, setCamera] = useState<Facing | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const nativeRear = useRef<HTMLInputElement>(null);
  const nativeSelfie = useRef<HTMLInputElement>(null);

  const openCamera = (facing: Facing) => {
    if (liveCameraAvailable()) setCamera(facing);
    // Fallback: the OS camera app (works on mobile even without HTTPS).
    else (facing === "user" ? nativeSelfie : nativeRear).current?.click();
  };

  const pick = (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    if (f) onFile(f);
    e.target.value = "";
  };

  const secondary = "inline-flex items-center gap-2 rounded-full border border-paper/15 bg-dusk-700/60 px-4 py-2.5 text-sm text-paper hover:border-sun/50 hover:bg-dusk-600";

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        const f = e.dataTransfer.files[0];
        if (f) onFile(f);
      }}
      className={cx(
        "group relative grid place-items-center rounded-[var(--radius-pane)] border-2 border-dashed text-center transition-colors",
        compact ? "min-h-40 p-6" : "min-h-[52dvh] p-10",
        over ? "border-sun bg-sun/5" : "border-paper/15 hover:border-sun/50",
      )}
    >
      <div className="flex flex-col items-center gap-4">
        <span className="grid size-14 place-items-center rounded-2xl bg-sun/15 text-sun">
          <ImagePlus size={26} />
        </span>
        {children}
        <button type="button" onClick={() => input.current?.click()} className="rounded-full bg-paper px-5 py-2.5 text-sm font-semibold text-dusk-900 hover:bg-sun-soft">
          Choose a photo
        </button>
        <div className="flex flex-wrap items-center justify-center gap-2">
          <button type="button" onClick={() => openCamera("environment")} className={secondary}>
            <Camera size={16} /> Take a photo
          </button>
          <button type="button" onClick={() => openCamera("user")} className={secondary}>
            <UserRound size={16} /> Selfie
          </button>
        </div>
        <span className="text-xs text-haze">JPEG, PNG, HEIC, WEBP up to 40 MB, or drop it here</span>
      </div>

      {/* No `capture` here, so mobile offers the gallery as well as the camera. */}
      <input ref={input} type="file" accept={ACCEPT} className="sr-only" tabIndex={-1} onChange={pick} />
      <input ref={nativeRear} type="file" accept={ACCEPT} capture="environment" className="sr-only" tabIndex={-1} onChange={pick} />
      <input ref={nativeSelfie} type="file" accept={ACCEPT} capture="user" className="sr-only" tabIndex={-1} onChange={pick} />

      {camera && createPortal(
        <CameraCapture key={camera} open onClose={() => setCamera(null)} onCapture={onFile} facing={camera} backgrounds={backgrounds}
          title={camera === "user" ? "Take a selfie" : "Take a photo"} />,
        document.body,
      )}
    </div>
  );
}
