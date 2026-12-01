import type { ImageSegmenter } from "@mediapipe/tasks-vision";

export type LiveBackground = { kind: "none" } | { kind: "blur" } | { kind: "image"; key: string; img: HTMLImageElement };

const MAX_W = 1280;   // preview resolution: smooth frame rate on phones; the captured photo is full size

/**
 * Real-time background replacement for the camera preview.
 *
 * Per frame, at the segmenter's mask resolution (cheap):
 *  1. motion-adaptive temporal smoothing: steady edges when still, no lag when moving;
 *  2. closing + enclosed-hole fill: logos, text and buttons on clothes never punch holes;
 *  3. guided filter with the camera frame as guide: the edge snaps to real hair and
 *     shoulder edges instead of a blocky blob, and doubtful patches drop out.
 * The background is pre-rendered once per choice, so nothing heavy runs per frame.
 * The captured photo is blended again at full quality on the server.
 */
export class LiveComposer {
  private raf = 0;
  private prev: Float32Array | null = null;
  private mask = document.createElement("canvas");
  private guide = document.createElement("canvas");
  private person = document.createElement("canvas");
  private bgCache = document.createElement("canvas");
  private small = document.createElement("canvas");
  private bg: LiveBackground = { kind: "none" };
  private bgDirty = true;
  private tint = "rgb(128,128,128)";
  private lastTs = -1;
  private maskImg: ImageData | null = null;

  constructor(private out: HTMLCanvasElement, private video: HTMLVideoElement, private seg: ImageSegmenter, private mirror: () => boolean) {}

  setBackground(bg: LiveBackground) {
    this.bg = bg;
    this.bgDirty = true;
    if (bg.kind === "image") this.tint = averageColour(bg.img);
  }

  start() {
    const loop = () => {
      this.frame();
      this.raf = requestAnimationFrame(loop);
    };
    this.raf = requestAnimationFrame(loop);
  }

  stop() {
    cancelAnimationFrame(this.raf);
  }

  private frame() {
    const v = this.video;
    if (!v.videoWidth || v.readyState < 2 || this.bg.kind === "none") return;
    const k = Math.min(1, MAX_W / v.videoWidth);
    const w = Math.round(v.videoWidth * k), h = Math.round(v.videoHeight * k);
    if (this.out.width !== w || this.out.height !== h) {
      this.out.width = this.person.width = this.bgCache.width = w;
      this.out.height = this.person.height = this.bgCache.height = h;
      this.bgDirty = true;
    }
    const ts = performance.now();
    if (ts <= this.lastTs) return;
    this.lastTs = ts;
    this.seg.segmentForVideo(v, ts, (res) => {
      const m = res.confidenceMasks?.[0];
      if (!m) return;
      this.updateMask(m.getAsFloat32Array(), m.width, m.height);
    });
    this.compose(w, h);
  }

  private updateMask(data: Float32Array, mw: number, mh: number) {
    const n = mw * mh;
    // 1. motion-adaptive temporal smoothing
    if (!this.prev || this.prev.length !== n) this.prev = Float32Array.from(data);
    else {
      const p = this.prev;
      for (let i = 0; i < n; i++) {
        const d = data[i] - p[i];
        p[i] += d * (Math.abs(d) > 0.3 ? 0.9 : 0.4);
      }
    }
    // 2. close small gaps, then fill holes enclosed by the person (shirt text, logos)
    let a = close3(this.prev, mw, mh);
    a = fillHoles(a, mw, mh);
    // 3. guided filter with the frame's luminance: edges follow the real image
    const g = this.guideLuma(mw, mh);
    if (g) {
      const r = Math.max(2, Math.round(mw / 64));
      const refined = guidedFilter(g, a, mw, mh, r, 0.004);
      const core = erode(a, mw, mh, r);                     // solid interior stays person
      for (let i = 0; i < a.length; i++) refined[i] = Math.max(refined[i], core[i]);
      a = refined;
    }
    // write alpha (smoothstep keeps a solid core and a soft, narrow edge)
    if (this.mask.width !== mw || this.mask.height !== mh || !this.maskImg) {
      this.mask.width = mw;
      this.mask.height = mh;
      this.maskImg = this.mask.getContext("2d")!.createImageData(mw, mh);
    }
    const out = this.maskImg.data;
    for (let i = 0; i < n; i++) {
      let t = (a[i] - 0.4) / 0.4;
      t = t < 0 ? 0 : t > 1 ? 1 : t;
      out[i * 4 + 3] = t * t * (3 - 2 * t) * 255;
    }
    this.mask.getContext("2d")!.putImageData(this.maskImg, 0, 0);
  }

  private guideLuma(mw: number, mh: number): Float32Array | null {
    this.guide.width = mw;
    this.guide.height = mh;
    const ctx = this.guide.getContext("2d", { willReadFrequently: true })!;
    ctx.drawImage(this.video, 0, 0, mw, mh);
    try {
      const d = ctx.getImageData(0, 0, mw, mh).data;
      const g = new Float32Array(mw * mh);
      for (let i = 0; i < g.length; i++) g[i] = (0.299 * d[i * 4] + 0.587 * d[i * 4 + 1] + 0.114 * d[i * 4 + 2]) / 255;
      return g;
    } catch {
      return null;
    }
  }

  private renderBackground(w: number, h: number) {
    const ctx = this.bgCache.getContext("2d")!;
    if (this.bg.kind === "image") {
      ctx.filter = `blur(${Math.max(1, Math.round(w / 600))}px)`;   // a little lens softness, like a real background
      drawCover(ctx, this.bg.img, w, h);
      ctx.filter = "none";
    }
    this.bgDirty = false;
  }

  private drawMirrored(ctx: CanvasRenderingContext2D, src: CanvasImageSource, w: number, h: number, mirror: boolean) {
    ctx.save();
    if (mirror) {
      ctx.translate(w, 0);
      ctx.scale(-1, 1);
    }
    ctx.drawImage(src, 0, 0, w, h);
    ctx.restore();
  }

  private compose(w: number, h: number) {
    if (!this.maskImg) return;
    const mirror = this.mirror();
    const p = this.person.getContext("2d")!;
    p.globalCompositeOperation = "source-over";
    p.clearRect(0, 0, w, h);
    this.drawMirrored(p, this.video, w, h, mirror);
    if (this.bg.kind === "image") {                           // sit in the scene's light
      p.globalCompositeOperation = "soft-light";
      p.globalAlpha = 0.2;
      p.fillStyle = this.tint;
      p.fillRect(0, 0, w, h);
      p.globalAlpha = 1;
    }
    p.globalCompositeOperation = "destination-in";
    p.imageSmoothingEnabled = true;
    p.imageSmoothingQuality = "high";                         // smooth upscaling = soft, even edge
    this.drawMirrored(p, this.mask, w, h, mirror);
    p.globalCompositeOperation = "source-over";

    const o = this.out.getContext("2d")!;
    if (this.bg.kind === "blur") {
      // cheap strong blur: down-sample the frame, then scale it back up
      const sw = Math.max(16, Math.round(w / 24)), sh = Math.max(9, Math.round(h / 24));
      this.small.width = sw;
      this.small.height = sh;
      const s = this.small.getContext("2d")!;
      this.drawMirrored(s, this.video, sw, sh, mirror);
      o.imageSmoothingEnabled = true;
      o.imageSmoothingQuality = "high";
      o.drawImage(this.small, 0, 0, w, h);
    } else {
      if (this.bgDirty) this.renderBackground(w, h);
      o.drawImage(this.bgCache, 0, 0);
    }
    o.drawImage(this.person, 0, 0);
  }
}

/** 3x3 max then 3x3 min (morphological closing) on a float mask. */
function close3(src: Float32Array, w: number, h: number): Float32Array {
  const pass = (a: Float32Array, max: boolean) => {
    const out = new Float32Array(a.length);
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        let v = a[y * w + x];
        for (let dy = -1; dy <= 1; dy++) {
          const yy = y + dy;
          if (yy < 0 || yy >= h) continue;
          for (let dx = -1; dx <= 1; dx++) {
            const xx = x + dx;
            if (xx < 0 || xx >= w) continue;
            const u = a[yy * w + xx];
            v = max ? (u > v ? u : v) : (u < v ? u : v);
          }
        }
        out[y * w + x] = v;
      }
    }
    return out;
  };
  return pass(pass(src, true), false);
}

/** 1 where the whole (2r+1) square around a pixel is person, else 0. */
function erode(a: Float32Array, w: number, h: number, r: number): Float32Array {
  const bin = new Float32Array(a.length);
  for (let i = 0; i < a.length; i++) bin[i] = a[i] >= 0.5 ? 1 : 0;
  const m = boxFilter(bin, w, h, r);
  const out = new Float32Array(a.length);
  for (let i = 0; i < a.length; i++) out[i] = m[i] > 0.999 ? 1 : 0;
  return out;
}

/** Set background "holes" fully enclosed by the person (not touching the frame edge) to person. */
function fillHoles(a: Float32Array, w: number, h: number): Float32Array {
  const outside = new Uint8Array(w * h);
  const stack: number[] = [];
  const bgPix = (i: number) => a[i] < 0.5;
  const push = (i: number) => { if (!outside[i] && bgPix(i)) { outside[i] = 1; stack.push(i); } };
  for (let x = 0; x < w; x++) { push(x); push((h - 1) * w + x); }
  for (let y = 0; y < h; y++) { push(y * w); push(y * w + w - 1); }
  while (stack.length) {
    const i = stack.pop()!;
    const x = i % w, y = (i - x) / w;
    if (x > 0) push(i - 1);
    if (x < w - 1) push(i + 1);
    if (y > 0) push(i - w);
    if (y < h - 1) push(i + w);
  }
  const out = Float32Array.from(a);
  for (let i = 0; i < out.length; i++) if (bgPix(i) && !outside[i]) out[i] = 1;
  return out;
}

function boxFilter(src: Float32Array, w: number, h: number, r: number): Float32Array {
  const tmp = new Float32Array(src.length), out = new Float32Array(src.length);
  for (let y = 0; y < h; y++) {           // horizontal running sum
    let s = 0;
    const row = y * w;
    for (let x = -r; x <= r; x++) s += src[row + Math.min(w - 1, Math.max(0, x))];
    for (let x = 0; x < w; x++) {
      tmp[row + x] = s / (2 * r + 1);
      s += src[row + Math.min(w - 1, x + r + 1)] - src[row + Math.max(0, x - r)];
    }
  }
  for (let x = 0; x < w; x++) {           // vertical running sum
    let s = 0;
    for (let y = -r; y <= r; y++) s += tmp[Math.min(h - 1, Math.max(0, y)) * w + x];
    for (let y = 0; y < h; y++) {
      out[y * w + x] = s / (2 * r + 1);
      s += tmp[Math.min(h - 1, y + r + 1) * w + x] - tmp[Math.max(0, y - r) * w + x];
    }
  }
  return out;
}

/** Guided filter (He et al.): edge-aware refinement of mask p following guide I. */
function guidedFilter(I: Float32Array, p: Float32Array, w: number, h: number, r: number, eps: number): Float32Array {
  const n = I.length;
  const II = new Float32Array(n), Ip = new Float32Array(n);
  for (let i = 0; i < n; i++) { II[i] = I[i] * I[i]; Ip[i] = I[i] * p[i]; }
  const mI = boxFilter(I, w, h, r), mp = boxFilter(p, w, h, r), mII = boxFilter(II, w, h, r), mIp = boxFilter(Ip, w, h, r);
  const A = new Float32Array(n), B = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    const varI = mII[i] - mI[i] * mI[i];
    const cov = mIp[i] - mI[i] * mp[i];
    A[i] = cov / (varI + eps);
    B[i] = mp[i] - A[i] * mI[i];
  }
  const mA = boxFilter(A, w, h, r), mB = boxFilter(B, w, h, r);
  const q = new Float32Array(n);
  for (let i = 0; i < n; i++) q[i] = mA[i] * I[i] + mB[i];
  return q;
}

function drawCover(ctx: CanvasRenderingContext2D, img: HTMLImageElement, w: number, h: number) {
  const s = Math.max(w / img.naturalWidth, h / img.naturalHeight);
  const dw = img.naturalWidth * s, dh = img.naturalHeight * s;
  ctx.drawImage(img, (w - dw) / 2, (h - dh) * 0.45, dw, dh);
}

function averageColour(img: HTMLImageElement): string {
  const c = document.createElement("canvas");
  c.width = c.height = 16;
  const ctx = c.getContext("2d")!;
  try {
    ctx.drawImage(img, 0, 0, 16, 16);
    const d = ctx.getImageData(0, 0, 16, 16).data;
    let r = 0, g = 0, b = 0;
    for (let i = 0; i < d.length; i += 4) { r += d[i]; g += d[i + 1]; b += d[i + 2]; }
    const n = d.length / 4;
    return `rgb(${Math.round(r / n)},${Math.round(g / n)},${Math.round(b / n)})`;
  } catch {
    return "rgb(128,128,128)";
  }
}

/** Load a background template image for drawing on a canvas. */
export function loadImage(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error("Couldn't load this background."));
    img.src = src;
  });
}
