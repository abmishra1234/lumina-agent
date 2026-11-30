import { Camera, RefreshCw, SwitchCamera } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button, Modal } from "./ui";

type Facing = "user" | "environment";

const today = () => new Date().toISOString().slice(0, 10);

/** Live camera capture in a modal. Returns a JPEG File named after today's date. */
export function CameraCapture({ open, onClose, onCapture, title = "Take a photo", facing: initialFacing = "user", guide }: {
  open: boolean;
  onClose: () => void;
  onCapture: (f: File) => void;
  title?: string;
  facing?: Facing;
  guide?: "face" | "body";
}) {
  const video = useRef<HTMLVideoElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const [facing, setFacing] = useState<Facing>(initialFacing);
  const [error, setError] = useState<string | null>(null);
  const [shot, setShot] = useState<{ file: File; url: string } | null>(null);
  const [countdown, setCountdown] = useState<number | null>(null);

  const stop = useCallback(() => {
    stream.current?.getTracks().forEach((t) => t.stop());
    stream.current = null;
  }, []);

  useEffect(() => {
    if (!open || shot) return;
    let cancelled = false;
    setError(null);
    if (!navigator.mediaDevices?.getUserMedia) {
      setError("This browser can't open the camera here. Use Upload instead.");
      return;
    }
    navigator.mediaDevices
      .getUserMedia({ video: { facingMode: facing, width: { ideal: 1920 }, height: { ideal: 1080 } }, audio: false })
      .then((s) => {
        if (cancelled) return s.getTracks().forEach((t) => t.stop());
        stream.current = s;
        if (video.current) video.current.srcObject = s;
      })
      .catch((e: DOMException) =>
        setError(e.name === "NotAllowedError" ? "Camera permission was denied. Allow it in your browser's site settings, or use Upload instead."
          : e.name === "NotFoundError" ? "No camera was found on this device. Use Upload instead."
          : "The camera couldn't start. It may be in use by another app."));
    return () => {
      cancelled = true;
      stop();
    };
  }, [open, facing, shot, stop]);

  useEffect(() => {
    if (!open) {
      stop();
      setShot((s) => (s && URL.revokeObjectURL(s.url), null));
      setCountdown(null);
      setFacing(initialFacing);
    }
  }, [open, initialFacing, stop]);

  const snap = () => {
    const v = video.current;
    if (!v || !v.videoWidth) return;
    const c = document.createElement("canvas");
    c.width = v.videoWidth;
    c.height = v.videoHeight;
    c.getContext("2d")!.drawImage(v, 0, 0);   // saved un-mirrored, as others see you
    c.toBlob((b) => {
      if (!b) return;
      const file = new File([b], `${guide === "face" || facing === "user" ? "selfie" : "photo"}-${today()}.jpg`, { type: "image/jpeg", lastModified: Date.now() });
      stop();
      setShot({ file, url: URL.createObjectURL(b) });
    }, "image/jpeg", 0.92);
  };

  const timedSnap = () => {
    let n = 3;
    setCountdown(n);
    const id = setInterval(() => {
      n -= 1;
      if (n <= 0) {
        clearInterval(id);
        setCountdown(null);
        snap();
      } else setCountdown(n);
    }, 1000);
  };

  return (
    <Modal open={open} onClose={onClose} title={title} wide>
      {error ? (
        <p role="alert" className="rounded-2xl bg-alarm/10 p-4 text-sm text-alarm">{error}</p>
      ) : (
        <div className="relative overflow-hidden rounded-[18px] bg-dusk-950">
          {shot ? (
            <img src={shot.url} alt="Captured photo" className="max-h-[62dvh] w-full object-contain" />
          ) : (
            <>
              <video ref={video} autoPlay playsInline muted aria-label="Camera preview"
                className="max-h-[62dvh] w-full object-contain" style={facing === "user" ? { transform: "scaleX(-1)" } : undefined} />
              {guide === "face" && (
                <div aria-hidden className="pointer-events-none absolute left-1/2 top-1/2 h-[62%] aspect-[3/4] -translate-x-1/2 -translate-y-1/2 rounded-[50%] border-2 border-dashed border-sun/70" />
              )}
              {countdown !== null && (
                <span className="absolute inset-0 grid place-items-center text-7xl font-semibold text-paper drop-shadow">{countdown}</span>
              )}
            </>
          )}
        </div>
      )}
      <p className="mt-3 text-xs text-haze">
        {guide === "face" ? "Face the camera in good, even light, with your whole face inside the oval. Remove sunglasses."
          : guide === "body" ? "Stand back so your full or upper body is in frame. Use even light and a plain background if you can."
          : "Hold steady and frame your shot. Lumina will work on the light afterwards."}
      </p>
      <div className="mt-4 flex flex-wrap justify-end gap-2">
        {shot ? (
          <>
            <Button onClick={() => setShot((s) => (s && URL.revokeObjectURL(s.url), null))}><RefreshCw size={16} /> Retake</Button>
            <Button variant="sun" onClick={() => { onCapture(shot.file); onClose(); }}>Use this photo</Button>
          </>
        ) : !error && (
          <>
            <Button variant="quiet" onClick={() => setFacing((f) => (f === "user" ? "environment" : "user"))}><SwitchCamera size={16} /> Switch camera</Button>
            <Button onClick={timedSnap} disabled={countdown !== null}>3s timer</Button>
            <Button variant="sun" onClick={snap} disabled={countdown !== null}><Camera size={16} /> Capture</Button>
          </>
        )}
      </div>
    </Modal>
  );
}
