import type { BackgroundTemplate, Capabilities, PreviewResult, SessionView, Selection, StepAdjustment } from "./types";

const BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? "/api";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(BASE + path, init);
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const j = await res.json();
      msg = typeof j.detail === "string" ? j.detail : msg;
    } catch {
      /* non-JSON error */
    }
    throw new ApiError(res.status, msg);
  }
  const type = res.headers.get("content-type") ?? "";
  return (type.includes("json") ? res.json() : res.blob()) as Promise<T>;
}

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  base: BASE,
  capabilities: () => req<Capabilities>("/capabilities"),
  scenes: () => req<{ key: string; prompt: string; palette: number[][] }[]>("/sessions/meta/scenes"),
  backgrounds: () => req<{ templates: BackgroundTemplate[]; can_create: boolean }>("/backgrounds"),
  backgroundUrl: (key: string, w?: number) => `${BASE}/backgrounds/${key}/image${w ? `?w=${w}` : ""}`,
  createBackground: (key: string) => req<BackgroundTemplate>(`/backgrounds/${key}/create`, { method: "POST" }),
  uploadBackground(file: File, name: string, place = "") {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("name", name);
    fd.append("place", place);
    return req<BackgroundTemplate>("/backgrounds", { method: "POST", body: fd });
  },
  deleteBackground: (key: string) => req(`/backgrounds/${key}`, { method: "DELETE" }),
  /** Blend a captured photo with a background into one image (full quality, not stored). */
  composeCapture(file: File, mode: "scene" | "blur", key = "") {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("mode", mode);
    fd.append("key", key);
    return req<Blob>("/backgrounds/compose", { method: "POST", body: fd });
  },

  createSession(file: File, opts: { keepExif: boolean; cloud: boolean; dreamScene?: boolean }) {
    const fd = new FormData();
    fd.append("file", file);
    if (opts.dreamScene) fd.append("dream_scene", "true");
    fd.append("keep_exif", String(opts.keepExif));
    fd.append("cloud_allowed", String(opts.cloud));
    return req<SessionView>("/sessions", { method: "POST", body: fd });
  },
  session: (sid: string) => req<SessionView>(`/sessions/${sid}`),
  select: (sid: string, body: { selections: Selection[]; protected: string[]; cloud_allowed: boolean; end_session?: boolean; scene_prompt?: string; scene_key?: string; auto?: boolean; looks?: string[] }) =>
    req<SessionView>(`/sessions/${sid}/select`, json(body)),
  preview: (sid: string, body: { candidate: number; steps: StepAdjustment[]; final?: boolean }, signal?: AbortSignal) =>
    req<PreviewResult>(`/sessions/${sid}/preview`, { ...json(body), signal }),
  feedback: (sid: string, body: { choose_candidate?: number; use_preview?: string; rating?: number; text?: string; reject?: boolean; checkout_version?: string; end_session?: boolean; story_context?: Record<string, string> }) =>
    req<SessionView>(`/sessions/${sid}/feedback`, json(body)),
  imageUrl: (sid: string, iid: string, w?: number) => `${BASE}/sessions/${sid}/images/${iid}${w ? `?w=${w}` : ""}`,
  exportUrl: (sid: string, iid: string, fmt: string, upscale: number, badge: boolean) =>
    `${BASE}/sessions/${sid}/export?image_id=${iid}&fmt=${fmt}&upscale=${upscale}&badge=${badge}`,
  deleteSession: (sid: string) => req(`/sessions/${sid}`, { method: "DELETE" }),

  publishPrepare: (body: unknown) => req<any>("/publish/prepare", json(body)),
  publishConfirm: (body: unknown) => req<any>("/publish/confirm", json(body)),
  oauthStart: (platform: string) => req<{ url: string }>(`/oauth/${platform}/start`),

  advanceCatalogue: (kind: string) => req<any>(`/advance/catalogue/${kind}`),
  advanceStart(file: File, selfie: File | null, f: { age: number; consent: boolean; kind: string; cloud: boolean }) {
    const fd = new FormData();
    fd.append("file", file);
    if (selfie) fd.append("selfie", selfie);
    fd.append("declared_age", String(f.age));
    fd.append("consent", String(f.consent));
    fd.append("catalogue_kind", f.kind);
    fd.append("cloud_allowed", String(f.cloud));
    return req<any>("/advance/start", { method: "POST", body: fd });
  },
  advanceTransform: (sid: string, body: unknown) => req<any>(`/advance/${sid}/transform`, json(body)),

  screening: () => req<{ questions: { id: string; q: string }[]; disclaimer: string }>("/coach/screening"),
  coachPlan: (body: unknown) => req<any>("/coach/plan", json(body)),
  coachProgress: (body: unknown) => req<any>("/coach/progress", json(body)),
  coachIcs: (body: unknown) => req<Blob>("/coach/ics", json(body)),
  products: (body: unknown) => req<any>("/coach/products", json(body)),

  shareCreate: (body: unknown) => req<{ share_id: string; revoke_key: string; expires: number }>("/share", json(body)),
  shareGet: (id: string) => req<{ ciphertext: string; iv: string; kind: string; recipient_label: string; expires: number; view_once: boolean }>(`/share/${id}`),
  shareRevoke: (id: string, key: string) => req(`/share/${id}`, { method: "DELETE", headers: { "x-revoke-key": key } }),
};
