import { Ban, Camera, Droplets, ImagePlus, Loader2, RefreshCw, Sparkles, SwitchCamera } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { LiveComposer, loadImage, type LiveBackground } from "../lib/liveBackground";
import { loadSegmenter } from "../lib/segmenter";
import type { BackgroundTemplate } from "../lib/types";
import { Button, Modal, cx, useToast } from "./ui";

type Facing = "user" | "environment";

/** What was added at capture: the photo itself already contains the background. */
export type CaptureInfo = { background?: "scene" | "blur" };

const today = () => new Date().toISOString().slice(0, 10);

/** Live camera capture in a modal. Returns a JPEG File named after today's date. */
export function CameraCapture({ open, onClose, onCapture, title = "Take a photo", facing: initialFacing = "user", guide, backgrounds = false }: {
  open: boolean;
  onClose: () => void;
  onCapture: (f: File, info?: CaptureInfo) => void;
  title?: string;
  facing?: Facing;
  guide?: "face" | "body";
  /** Offer a live virtual background (destination templates, blur or your own). */
  backgrounds?: boolean;
}) {
  const toast = useToast();
  const video = useRef<HTMLVideoElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const composer = useRef<LiveComposer | null>(null);
  const [facing, setFacing] = useState<Facing>(initialFacing);
  const facingRef = useRef(facing);
  facingRef.current = facing;
  const [error, setError] = useState<string | null>(null);
  const [shot, setShot] = useState<{ file: File; url: string; background?: "scene" | "blur"; composing?: boolean } | null>(null);
  const [countdown, setCountdown] = useState<number | null>(null);
  const [bg, setBg] = useState<LiveBackground>({ kind: "none" });
  const [bgBusy, setBgBusy] = useState<string | null>(null);
  const live = bg.kind !== "none";

  const stop = useCallback(() => {
    composer.current?.stop();
    composer.current = null;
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
      setBg({ kind: "none" });
    }
  }, [open, initialFacing, stop]);

  // live virtual background: start the compositor when a background is chosen
  useEffect(() => {
    if (!live || shot || !open) return;
    let cancelled = false;
    (async () => {
      try {
        const seg = await loadSegmenter();
        if (cancelled || !video.current || !canvas.current) return;
        if (!composer.current) {
          composer.current = new LiveComposer(canvas.current, video.current, seg, () => facingRef.current === "user");
          composer.current.start();
        }
        composer.current.setBackground(bg);
      } catch {
        if (!cancelled) {
          toast("Live backgrounds aren't supported in this browser. You can still add one in the Studio.", "error");
          setBg({ kind: "none" });
        }
      }
    })();
    return () => { cancelled = true; };
  }, [bg, live, shot, open, facing, toast]);

  useEffect(() => {
    if (!live) {
      composer.current?.stop();
      composer.current = null;
    }
  }, [live]);

  const chooseBg = async (choice: { kind: "none" } | { kind: "blur" } | { kind: "scene"; key: string }) => {
    if (choice.kind !== "scene") return setBg(choice);
    setBgBusy(choice.key);
    try {
      const img = await loadImage(api.backgroundUrl(choice.key, 1600));
      setBg({ kind: "image", key: choice.key, img });
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setBgBusy(null);
    }
  };

  const snap = () => {
    const v = video.current;
    if (!v || !v.videoWidth) return;
    const c = document.createElement("canvas");
    c.width = v.videoWidth;
    c.height = v.videoHeight;
    c.getContext("2d")!.drawImage(v, 0, 0);   // raw frame, un-mirrored as others see you; the Studio blends the background
    const choice = bg;
    const previewSrc = live && canvas.current ? canvas.current : null;
    const name = `${guide === "face" || facing === "user" ? "selfie" : "photo"}-${today()}.jpg`;
    const asFile = (b: Blob) => new File([b], name, { type: "image/jpeg", lastModified: Date.now() });
    c.toBlob((b) => {
      if (!b) return;
      if (!previewSrc || choice.kind === "none") {
        stop();
        setShot({ file: asFile(b), url: URL.createObjectURL(b) });
        return;
      }
      // With a background: the captured photo IS the blend. Show the live blend at once,
      // then swap in the full-quality one (hair edges, light and depth matched).
      previewSrc.toBlob((pb) => {
        const quick = pb ?? b;
        const background = choice.kind === "blur" ? "blur" : "scene";
        stop();
        setShot({ file: asFile(quick), url: URL.createObjectURL(quick), background, composing: true });
        api.composeCapture(asFile(b), background, choice.kind === "image" ? choice.key : "")
          .then((blend) => setShot((s) => {
            if (!s) return s;
            URL.revokeObjectURL(s.url);
            return { file: asFile(blend), url: URL.createObjectURL(blend), background, composing: false };
          }))
          .catch((e) => {
            toast(`${(e as Error).message} Using the live blend instead.`, "error");
            setShot((s) => (s ? { ...s, composing: false } : s));
          });
      }, "image/jpeg", 0.92);
    }, "image/jpeg", 0.95);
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
            <>
              <img src={shot.url} alt="Captured photo" className={cx("max-h-[62dvh] w-full object-contain transition", shot.composing && "opacity-70")} />
              {shot.composing && (
                <span className="absolute inset-x-0 bottom-3 mx-auto flex w-fit items-center gap-2 rounded-full bg-dusk-950/80 px-3 py-1.5 text-xs text-paper">
                  <Loader2 size={14} className="animate-spin" /> Blending you into the background…
                </span>
              )}
            </>
          ) : (
            <>
              <video ref={video} autoPlay playsInline muted aria-label="Camera preview"
                className={cx("max-h-[62dvh] w-full object-contain", live && "pointer-events-none absolute inset-0 opacity-0")}
                style={facing === "user" ? { transform: "scaleX(-1)" } : undefined} />
              <canvas ref={canvas} aria-label="Camera preview with background" className={cx("max-h-[62dvh] w-full object-contain", !live && "hidden")} />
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
      {backgrounds && !shot && !error && <BackgroundStrip active={bg} busy={bgBusy} onChoose={chooseBg} />}
      <p className="mt-3 text-xs text-haze">
        {shot?.background ? "Your photo and the background are one image now. Retake to try another background."
          : live ? "Live preview. When you capture, you and the background are blended into one photo at full quality: hair edges, light and depth matched."
          : guide === "face" ? "Face the camera in good, even light, with your whole face inside the oval. Remove sunglasses."
          : guide === "body" ? "Stand back so your full or upper body is in frame. Use even light and a plain background if you can."
          : "Hold steady and frame your shot. Lumina will work on the light afterwards."}
      </p>
      <div className="mt-4 flex flex-wrap justify-end gap-2">
        {shot ? (
          <>
            <Button onClick={() => setShot((s) => (s && URL.revokeObjectURL(s.url), null))}><RefreshCw size={16} /> Retake</Button>
            <Button variant="sun" disabled={shot.composing} onClick={() => { onCapture(shot.file, { background: shot.background }); onClose(); }}>Use this photo</Button>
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

/** Background choices while capturing: destination templates first, then blur, none and your own. */
function BackgroundStrip({ active, busy, onChoose }: {
  active: LiveBackground;
  busy: string | null;
  onChoose: (c: { kind: "none" } | { kind: "blur" } | { kind: "scene"; key: string }) => void;
}) {
  const toast = useToast();
  const [templates, setTemplates] = useState<BackgroundTemplate[]>([]);
  const [canCreate, setCanCreate] = useState(false);
  const [working, setWorking] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const load = () => api.backgrounds().then((r) => { setTemplates(r.templates); setCanCreate(r.can_create); }).catch(() => {});
  useEffect(() => { load(); }, []);

  const pick = async (t: BackgroundTemplate) => {
    if (!t.ready) {
      if (!canCreate) return toast("This destination needs cloud AI on the server to create. Try another, or add your own.", "error");
      setWorking(t.key);
      try {
        await api.createBackground(t.key);
        await load();
      } catch (e) {
        return toast((e as Error).message, "error");
      } finally {
        setWorking(null);
      }
    }
    onChoose({ kind: "scene", key: t.key });
  };

  const upload = async (f: File) => {
    setWorking("upload");
    try {
      const t = await api.uploadBackground(f, f.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ").slice(0, 60));
      await load();
      onChoose({ kind: "scene", key: t.key });
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setWorking(null);
    }
  };

  const tile = "relative h-16 w-24 shrink-0 overflow-hidden rounded-xl text-left text-[10px] leading-tight text-paper ring-2 transition";
  const activeKey = active.kind === "image" ? active.key : active.kind;
  const ordered = [...templates.filter((t) => t.source === "builtin"), ...templates.filter((t) => t.source === "custom")];
  return (
    <div className="mt-3">
      <p className="mb-1.5 text-xs text-haze">Background</p>
      <div className="flex gap-2 overflow-x-auto pb-1">
        {ordered.map((t) => (
          <button key={t.key} type="button" onClick={() => pick(t)} disabled={!!working || !!busy} title={`${t.name}${t.place ? `, ${t.place}` : ""}`}
            aria-pressed={activeKey === t.key} className={cx(tile, activeKey === t.key ? "ring-sun" : "ring-transparent hover:ring-paper/30")}
            style={!t.ready && t.palette ? { background: `linear-gradient(180deg, rgb(${t.palette[0]}), rgb(${t.palette[1]}))` } : undefined}>
            {t.ready && <img src={api.backgroundUrl(t.key, 200)} alt="" loading="lazy" className="absolute inset-0 size-full object-cover" />}
            {(working === t.key || busy === t.key) && <span className="absolute inset-0 grid place-items-center bg-dusk-950/50"><Loader2 size={16} className="animate-spin" /></span>}
            {!t.ready && working !== t.key && <Sparkles size={12} className="absolute right-1 top-1" aria-label={canCreate ? "Created on first use" : "Needs cloud AI"} />}
            <span className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-dusk-950/90 to-transparent px-1 pb-0.5 pt-3">{t.name}</span>
          </button>
        ))}
        <button type="button" onClick={() => onChoose({ kind: "blur" })} aria-pressed={activeKey === "blur"}
          className={cx(tile, "flex flex-col items-center justify-center gap-1 bg-dusk-800", activeKey === "blur" ? "ring-sun" : "ring-transparent")}>
          <Droplets size={16} /> Blur
        </button>
        <button type="button" onClick={() => onChoose({ kind: "none" })} aria-pressed={activeKey === "none"}
          className={cx(tile, "flex flex-col items-center justify-center gap-1 bg-dusk-800", activeKey === "none" ? "ring-sun" : "ring-transparent")}>
          <Ban size={16} /> None
        </button>
        <button type="button" onClick={() => input.current?.click()} disabled={!!working}
          className={cx(tile, "flex flex-col items-center justify-center gap-1 border border-dashed border-paper/25 text-haze ring-transparent")}>
          {working === "upload" ? <Loader2 size={16} className="animate-spin" /> : <ImagePlus size={16} />} Your own
        </button>
      </div>
      <input ref={input} type="file" accept="image/jpeg,image/png,image/webp,image/heic,image/heif" className="sr-only" tabIndex={-1}
        onChange={(e) => { const f = e.target.files?.[0]; if (f) upload(f); e.target.value = ""; }} />
    </div>
  );
}
