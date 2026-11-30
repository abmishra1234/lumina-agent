import { Briefcase, Camera, Check, MessageCircle, Send, Users } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { useApp } from "../lib/app-context";
import type { StoryVariant } from "../lib/types";
import { vault } from "../lib/vault";
import { Button, Modal, Segmented, cx, inputCls, useToast } from "./ui";

const NETWORKS = [
  { id: "instagram", name: "Instagram", icon: Camera, aspects: ["4:5", "1:1", "9:16"] },
  { id: "facebook", name: "Facebook", icon: Users, aspects: ["1:1", "1.91:1"] },
  { id: "whatsapp", name: "WhatsApp", icon: MessageCircle, aspects: ["9:16"] },
  { id: "linkedin", name: "LinkedIn", icon: Briefcase, aspects: ["1:1", "1.91:1"] },
] as const;

type Creds = Record<string, Record<string, string>>;

/** One-confirmation publishing: prepare → review everything on one screen → confirm (FR-PUB-01). */
export function PublishSheet({ open, onClose, sessionId, imageId, variants, label = "ai_edited" }: {
  open: boolean;
  onClose: () => void;
  sessionId: string;
  imageId: string;
  variants: StoryVariant[];
  label?: "ai_edited" | "dream_scene" | "ai_goal";
}) {
  const toast = useToast();
  const { caps, unlocked } = useApp();
  const [variantIdx, setVariantIdx] = useState(0);
  const [chosen, setChosen] = useState<string[]>(["instagram", "whatsapp"]);
  const [aspects, setAspects] = useState<Record<string, string>>({ instagram: "4:5", facebook: "1:1", whatsapp: "9:16", linkedin: "1:1" });
  const [captions, setCaptions] = useState<Record<string, string>>({});
  const [prepared, setPrepared] = useState<any>(null);
  const [results, setResults] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [creds, setCreds] = useState<Creds>({});

  useEffect(() => {
    const v = variants[variantIdx];
    if (!v) return;
    const next: Record<string, string> = {};
    for (const n of NETWORKS) {
      const p = v.platforms[n.id];
      next[n.id] = p ? p.caption + (p.hashtags?.length ? "\n\n" + p.hashtags.join(" ") : "") : "";
    }
    setCaptions(next);
  }, [variantIdx, variants]);

  useEffect(() => {
    if (unlocked) vault.get<Creds>("social_creds", {}).then(setCreds);
    const onMsg = async (e: MessageEvent) => {
      if (e.data?.type !== "lumina-oauth") return;
      const merged = { ...creds, ...e.data.creds };
      setCreds(merged);
      if (vault.isUnlocked()) await vault.put("social_creds", merged);
      toast("Account connected. Tokens are stored only in your vault.");
    };
    addEventListener("message", onMsg);
    return () => removeEventListener("message", onMsg);
  }, [unlocked]);

  const connect = async (platform: string) => {
    try {
      const { url } = await api.oauthStart(platform);
      window.open(url, "lumina-oauth", "width=560,height=720");
    } catch (e) {
      toast((e as Error).message, "error");
    }
  };

  const prepare = async () => {
    setBusy(true);
    try {
      const p = await api.publishPrepare({
        session_id: sessionId, image_id: imageId, platforms: chosen, captions, aspects,
        alt_text: variants[variantIdx]?.alt_text ?? "", label, visible_badge: true,
      });
      setPrepared(p);
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setBusy(false);
    }
  };

  const confirm = async () => {
    setBusy(true);
    try {
      const r = await api.publishConfirm({
        confirmation_token: prepared.confirmation_token, confirmed: true, session_id: sessionId,
        variants: prepared.variants, alt_text: prepared.alt_text, credentials: creds,
      });
      if (vault.isUnlocked())
        await vault.logConsent({ purpose: "Publish post", items: ["final image", "caption"], destination: chosen.join(", ") });
      const wa = r.results.whatsapp;
      if (wa?.status === "share_intent") {
        const imgRes = await fetch(api.imageUrl(sessionId, prepared.variants.whatsapp.image_id));
        const file = new File([await imgRes.blob()], "lumina.jpg", { type: "image/jpeg" });
        if (navigator.canShare?.({ files: [file] })) {
          await navigator.share({ files: [file], text: prepared.variants.whatsapp.caption }).catch(() => {});
        } else window.open(wa.intent_url, "_blank", "noopener");
      }
      setResults(r);
      toast(r.dry_run ? "Published in demo mode — no real posts were made." : "Published.");
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setBusy(false);
    }
  };

  const reset = () => {
    setPrepared(null);
    setResults(null);
    onClose();
  };

  return (
    <Modal open={open} onClose={reset} title={results ? "Published" : prepared ? "Review and publish" : "Share your story"} wide>
      {!prepared && (
        <div className="space-y-6">
          {variants.length > 0 && (
            <div className="flex flex-wrap items-center gap-3">
              <span className="text-sm text-haze">Story tone</span>
              <Segmented label="Story tone" value={String(variantIdx)} onChange={(v) => setVariantIdx(Number(v))}
                options={variants.map((v, i) => ({ value: String(i), label: v.tone }))} />
            </div>
          )}
          <div className="grid gap-4 md:grid-cols-2">
            {NETWORKS.map((n) => {
              const on = chosen.includes(n.id);
              const connected = n.id === "whatsapp" || Boolean(creds[n.id]);
              return (
                <div key={n.id} className={cx("rounded-2xl border p-4 transition-colors", on ? "border-sun/60 bg-sun/5" : "border-paper/10")}>
                  <div className="mb-3 flex items-center justify-between">
                    <button className="flex items-center gap-2 font-semibold" onClick={() => setChosen((c) => (on ? c.filter((x) => x !== n.id) : [...c, n.id]))} aria-pressed={on}>
                      <span className={cx("grid size-5 place-items-center rounded-md border", on ? "border-sun bg-sun text-dusk-900" : "border-paper/30")}>{on && <Check size={14} />}</span>
                      <n.icon size={18} /> {n.name}
                    </button>
                    {!connected ? (
                      <Button variant="quiet" className="!px-2 !py-1 text-xs" onClick={() => connect(n.id)}
                        disabled={(n.id === "linkedin" && !caps?.linkedin_oauth) || (n.id !== "linkedin" && !caps?.meta_oauth)}>
                        Connect account
                      </Button>
                    ) : (
                      <span className="text-xs text-mint">{n.id === "whatsapp" ? "Share sheet" : "Connected"}</span>
                    )}
                  </div>
                  {on && (
                    <>
                      <Segmented label={`${n.name} aspect ratio`} value={aspects[n.id]} onChange={(v) => setAspects((a) => ({ ...a, [n.id]: v }))}
                        options={n.aspects.map((a) => ({ value: a, label: a }))} />
                      <textarea className={cx(inputCls, "mt-3 h-28 resize-y text-sm")} value={captions[n.id] ?? ""} aria-label={`${n.name} caption`}
                        onChange={(e) => setCaptions((c) => ({ ...c, [n.id]: e.target.value }))} />
                    </>
                  )}
                </div>
              );
            })}
          </div>
          <p className="text-sm text-haze">
            Nothing is posted until you confirm on the next screen. Images carry an AI-edited label and provenance data.
            {caps?.publish_dry_run && " This server runs in demo mode, so posts are simulated."}
          </p>
          <div className="flex justify-end">
            <Button variant="sun" onClick={prepare} loading={busy} disabled={!chosen.length}>Review {chosen.length} {chosen.length === 1 ? "post" : "posts"}</Button>
          </div>
        </div>
      )}

      {prepared && !results && (
        <div className="space-y-5">
          <div className="grid gap-4 md:grid-cols-2">
            {Object.entries(prepared.variants as Record<string, { image_id: string; aspect: string; caption: string }>).map(([p, v]) => (
              <figure key={p} className="overflow-hidden rounded-2xl border border-paper/10">
                <img src={api.imageUrl(sessionId, v.image_id, 600)} alt={`${p} preview`} className="max-h-72 w-full bg-dusk-950 object-contain" />
                <figcaption className="space-y-1 p-3 text-sm">
                  <p className="font-semibold capitalize">{p} <span className="font-normal text-haze">{v.aspect}</span></p>
                  <p className="line-clamp-4 whitespace-pre-line text-haze">{v.caption}</p>
                </figcaption>
              </figure>
            ))}
          </div>
          <div className="flex flex-wrap justify-end gap-3">
            <Button onClick={() => setPrepared(null)}>Edit</Button>
            <Button variant="sun" onClick={confirm} loading={busy}><Send size={16} /> Publish to {Object.keys(prepared.variants).length} networks</Button>
          </div>
        </div>
      )}

      {results && (
        <ul className="space-y-3">
          {Object.entries(results.results as Record<string, any>).map(([p, r]) => (
            <li key={p} className="flex items-start justify-between gap-4 rounded-2xl bg-dusk-950/50 p-4">
              <span className="font-semibold capitalize">{p}</span>
              <span className="text-right text-sm text-haze">
                {r.status === "posted" ? <span className="text-mint">Posted{r.dry_run ? " (demo)" : ""}</span> : r.status === "share_intent" ? "Finish in WhatsApp" : r.reason ?? r.error ?? r.status}
              </span>
            </li>
          ))}
        </ul>
      )}
    </Modal>
  );
}
