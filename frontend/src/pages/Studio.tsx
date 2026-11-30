import { AnimatePresence, motion } from "motion/react";
import { Cloud, Cpu, Download, History, Mic, RotateCcw, Share2, ShieldCheck, Sparkles, Star, Wand2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { CompareSlider } from "../components/CompareSlider";
import { Dropzone } from "../components/Dropzone";
import { LoopStepper } from "../components/LoopStepper";
import { PublishSheet } from "../components/PublishSheet";
import { Button, Meter, Segmented, Toggle, cx, inputCls, useToast } from "../components/ui";
import { api } from "../lib/api";
import { useApp } from "../lib/app-context";
import type { Candidate, Deficiency, HealthReport, Intensity, Plan, Selection, SessionView } from "../lib/types";
import { vault } from "../lib/vault";

const INTENSITIES: { value: Intensity; label: string }[] = [
  { value: "subtle", label: "Subtle" },
  { value: "balanced", label: "Balanced" },
  { value: "bold", label: "Bold" },
];
const REGIONS = [
  { id: "face", label: "Don't touch my face" },
  { id: "background", label: "Keep the background" },
  { id: "sky", label: "Keep the sky" },
];
const CREATIVE = ["relight", "cinematic_grade", "warmth", "background_blur", "subject_pop", "super_resolution", "colorize"];

export default function Studio() {
  const toast = useToast();
  const { caps, cloudDefault } = useApp();
  const [view, setView] = useState<SessionView | null>(null);
  const [busy, setBusy] = useState(false);
  const [cloud, setCloud] = useState(cloudDefault);
  const [keepExif, setKeepExif] = useState(false);

  useEffect(() => {
    const sid = sessionStorage.getItem("lumina-session");
    if (sid) api.session(sid).then(setView).catch(() => sessionStorage.removeItem("lumina-session"));
  }, []);

  const run = async (fn: () => Promise<SessionView>) => {
    setBusy(true);
    try {
      const v = await fn();
      setView(v);
      sessionStorage.setItem("lumina-session", v.session_id);
      if (v.error) toast(v.error, "error");
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setBusy(false);
    }
  };

  const start = (f: File) => {
    if (cloud && vault.isUnlocked())
      vault.logConsent({ purpose: "AI Mode analysis & rendering (cloud models)", items: ["photo"], destination: "Lumina ephemeral cloud (deleted ≤15 min)" });
    run(() => api.createSession(f, { keepExif, cloud }));
  };

  const reset = () => {
    if (view) api.deleteSession(view.session_id).catch(() => {});
    sessionStorage.removeItem("lumina-session");
    setView(null);
  };

  if (!view) {
    return (
      <section className="grid items-center gap-10 py-6 lg:grid-cols-[1.05fr_1fr]">
        <div>
          <h1 className="display max-w-[14ch] text-5xl md:text-7xl">Every photo deserves better light.</h1>
          <p className="mt-6 max-w-[52ch] text-lg text-haze">
            Lumina's agents find what's holding a photo back: dim light, a lost pose, a dull figure, a cluttered background.
            You decide what to fix, and you approve every round. Nothing is posted or shared without your say.
          </p>
          <div className="mt-8 space-y-4 rounded-[var(--radius-pane)] border border-paper/10 p-5">
            <Toggle checked={cloud} onChange={setCloud} label="Allow cloud models for this photo"
              hint={caps?.claude || caps?.gemini ? "Unlocks AI relighting, pose refinement and Dream Scenes. The photo is processed in memory and deleted within 15 minutes." : "No cloud models are configured on this server. Everything runs on the built-in skills."} />
            <Toggle checked={keepExif} onChange={setKeepExif} label="Keep photo metadata" hint="Off by default: location and camera data are removed on import." />
          </div>
        </div>
        <Dropzone onFile={start}>
          <p className="display text-2xl">{busy ? "Reading the light…" : "Start with any photo"}</p>
        </Dropzone>
      </section>
    );
  }

  const intr = view.interrupt;
  const stageIdx = view.stage === "select" ? 1 : view.stage === "feedback" ? 3 : 0;
  return (
    <section className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-4">
        {view.stage !== "done" ? <LoopStepper active={stageIdx} iteration={view.iteration} /> : <h1 className="display text-4xl">Your photo is ready</h1>}
        <div className="flex gap-2">
          <Button variant="quiet" onClick={reset}><RotateCcw size={16} /> New photo</Button>
        </div>
      </div>
      {view.feedback_summary && view.stage === "select" && <p className="rounded-2xl bg-dusk-800 px-4 py-3 text-sm text-haze">{view.feedback_summary}</p>}
      {intr?.stage === "select" && <SelectStage view={view} report={intr.report} suggested={intr.suggested} busy={busy} onRun={run} />}
      {intr?.stage === "feedback" && <FeedbackStage view={view} candidates={intr.candidates} best={intr.best_index} plan={intr.plan} busy={busy} onRun={run} />}
      {view.stage === "done" && <DoneStage view={view} />}
      <VersionStrip view={view} busy={busy} onRun={run} />
    </section>
  );
}

/* ------------------------------------------------------------------ select */
function SelectStage({ view, report, suggested, busy, onRun }: { view: SessionView; report: HealthReport; suggested: Selection[]; busy: boolean; onRun: (fn: () => Promise<SessionView>) => void }) {
  const { caps } = useApp();
  const [sel, setSel] = useState<Record<string, Intensity>>(() => Object.fromEntries(suggested.map((s) => [s.id, s.intensity ?? "balanced"])));
  const [protect, setProtect] = useState<string[]>(view.protected);
  const [cloud, setCloud] = useState(false);
  const [scenes, setScenes] = useState<{ key: string; prompt: string; palette: number[][] }[]>([]);
  const [scene, setScene] = useState<string>("");
  const [scenePrompt, setScenePrompt] = useState("");
  useEffect(() => {
    api.scenes().then(setScenes).catch(() => {});
  }, []);

  const groups = useMemo(() => {
    const g: Record<string, Deficiency[]> = {};
    for (const d of report.deficiencies) (g[d.category] ??= []).push(d);
    return g;
  }, [report]);

  const toggle = (id: string) => setSel((s) => (id in s ? Object.fromEntries(Object.entries(s).filter(([k]) => k !== id)) : { ...s, [id]: "balanced" }));
  const autoBest = () => setSel(Object.fromEntries(report.auto_best.map((id) => [id, "balanced" as Intensity])));
  const dream = "dream_scene" in sel;

  const submit = () =>
    onRun(() =>
      api.select(view.session_id, {
        selections: Object.entries(sel).map(([id, intensity]) => ({ id, intensity })),
        protected: protect, cloud_allowed: cloud, scene_key: dream ? scene || undefined : undefined,
        scene_prompt: dream ? scenePrompt || undefined : undefined,
      }),
    );

  return (
    <div className="grid items-start gap-5 lg:grid-cols-[1.2fr_1fr]">
      <div className="pane overflow-hidden p-2">
        <img src={api.imageUrl(view.session_id, view.current_id, 1600)} alt="Current version" className="max-h-[68dvh] w-full rounded-[18px] object-contain" />
      </div>
      <div className="pane flex max-h-[78dvh] flex-col p-5">
        <div className="flex items-end justify-between gap-4">
          <div>
            <p className="text-sm text-haze">Image health</p>
            <p className="display text-6xl tabular-nums">{Math.round(report.overall_score)}<span className="text-2xl text-haze">/100</span></p>
          </div>
          <div className="text-right text-sm text-haze">
            <p><span className="capitalize">{report.scene_type.replace("_", " ")}</span>{report.people_count ? `, ${report.people_count} ${report.people_count === 1 ? "person" : "people"}` : ""}</p>
            <p>{report.source.includes("claude") ? "Analysed with vision AI + optics" : "Analysed on built-in optics"}</p>
          </div>
        </div>
        {report.policy_note && <p className="mt-3 flex gap-2 rounded-xl bg-rose/10 p-3 text-sm text-rose"><ShieldCheck size={18} className="shrink-0" />{report.policy_note}</p>}

        <div className="mt-4 flex items-center justify-between">
          <h2 className="font-semibold">What we found</h2>
          <Button variant="quiet" className="!py-1 text-xs" onClick={autoBest}><Wand2 size={14} /> Auto-best</Button>
        </div>
        <div className="-mx-1 mt-2 flex-1 space-y-4 overflow-y-auto px-1 pb-2">
          {Object.entries(groups).map(([cat, items]) => (
            <div key={cat}>
              <p className="mb-2 text-xs text-haze">{cat}</p>
              <div className="space-y-2">
                {items.map((d) => {
                  const on = d.id in sel;
                  return (
                    <div key={d.id} className={cx("rounded-2xl border p-3 transition-colors", on ? "border-sun/50 bg-sun/[.06]" : "border-paper/10", !d.available && "opacity-60")}>
                      <button className="flex w-full items-start gap-3 text-left" onClick={() => d.available && toggle(d.id)} aria-pressed={on} disabled={!d.available}>
                        <span className={cx("mt-0.5 grid size-5 shrink-0 place-items-center rounded-md border text-[10px]", on ? "border-sun bg-sun text-dusk-900" : "border-paper/30")}>{on && "✓"}</span>
                        <span className="min-w-0 flex-1">
                          <span className="flex items-center justify-between gap-2">
                            <span className="font-medium">{d.label}</span>
                            <span className="text-xs tabular-nums text-haze">+{d.est_gain} pts</span>
                          </span>
                          <span className="mt-0.5 block text-sm text-haze">{d.explanation}</span>
                          <span className="mt-2 block"><Meter value={d.severity} tone={d.severity > 60 ? "rose" : "sun"} /></span>
                        </span>
                      </button>
                      {on && <div className="mt-3 pl-8"><Segmented label={`${d.label} intensity`} value={sel[d.id]} options={INTENSITIES} onChange={(v) => setSel((s) => ({ ...s, [d.id]: v }))} /></div>}
                    </div>
                  );
                })}
              </div>
            </div>
          ))}
          <div>
            <p className="mb-2 text-xs text-haze">Creative touches</p>
            <div className="flex flex-wrap gap-2">
              {CREATIVE.map((id) => (
                <button key={id} onClick={() => toggle(id)} aria-pressed={id in sel}
                  className={cx("rounded-full border px-3 py-1.5 text-sm", id in sel ? "border-sun bg-sun text-dusk-900" : "border-paper/15 text-haze hover:text-paper")}>
                  {caps?.creative[id]?.label ?? id}
                </button>
              ))}
            </div>
          </div>
          <div className="rounded-2xl border border-paper/10 p-3">
            <button className="flex w-full items-center justify-between" onClick={() => toggle("dream_scene")} aria-pressed={dream}>
              <span className="flex items-center gap-2 font-medium"><Sparkles size={16} className="text-sun" /> Dream Scene</span>
              <span className="text-xs text-haze">{dream ? "On" : "Place yourself anywhere"}</span>
            </button>
            {dream && (
              <div className="mt-3 space-y-3">
                <div className="grid grid-cols-4 gap-2">
                  {scenes.map((s) => (
                    <button key={s.key} onClick={() => setScene(s.key)} aria-pressed={scene === s.key} title={s.prompt}
                      className={cx("aspect-[4/5] rounded-xl p-1.5 text-left text-[11px] leading-tight text-paper ring-2 transition", scene === s.key ? "ring-sun" : "ring-transparent")}
                      style={{ background: s.palette ? `linear-gradient(180deg, rgb(${s.palette[0]}), rgb(${s.palette[1]}))` : undefined }}>
                      <span className="rounded bg-dusk-950/60 px-1">{s.key.replace(/_/g, " ")}</span>
                    </button>
                  ))}
                </div>
                <input className={inputCls} placeholder="Or describe your dream scene: Ladakh lake at sunrise" value={scenePrompt} onChange={(e) => setScenePrompt(e.target.value)} />
                <p className="text-xs text-haze">Dream Scenes are labelled AI-edited, and captions never claim you were really there.</p>
              </div>
            )}
          </div>
          <div>
            <p className="mb-2 text-xs text-haze">Protect</p>
            <div className="flex flex-wrap gap-2">
              {REGIONS.map((r) => (
                <button key={r.id} onClick={() => setProtect((p) => (p.includes(r.id) ? p.filter((x) => x !== r.id) : [...p, r.id]))} aria-pressed={protect.includes(r.id)}
                  className={cx("rounded-full border px-3 py-1.5 text-sm", protect.includes(r.id) ? "border-mint bg-mint/15 text-mint" : "border-paper/15 text-haze")}>
                  {r.label}
                </button>
              ))}
            </div>
          </div>
          <Toggle checked={cloud} onChange={setCloud} label="Use cloud models this round" hint="Needed for relight, pose, object removal and photoreal Dream Scenes. Deleted within 15 minutes." />
        </div>
        <div className="mt-4 flex gap-3 border-t border-paper/10 pt-4">
          <Button variant="ghost" onClick={() => onRun(() => api.select(view.session_id, { selections: [], protected: [], cloud_allowed: false, end_session: true }))} disabled={busy}>Done</Button>
          <Button variant="sun" className="flex-1" onClick={submit} loading={busy} disabled={!Object.keys(sel).length}>
            {busy ? "Rendering…" : `Refine ${Object.keys(sel).length} ${Object.keys(sel).length === 1 ? "thing" : "things"}`}
          </Button>
        </div>
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------- feedback */
function FeedbackStage({ view, candidates, best, plan, busy, onRun }: { view: SessionView; candidates: Candidate[]; best: number; plan: Plan; busy: boolean; onRun: (fn: () => Promise<SessionView>) => void }) {
  const [pick, setPick] = useState(best);
  const [rating, setRating] = useState<number>(0);
  const [text, setText] = useState("");
  const [listening, setListening] = useState(false);
  const c = candidates[pick];

  const listen = () => {
    const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SR) return;
    const r = new SR();
    r.lang = navigator.language || "en-IN";
    r.onresult = (e: any) => setText((t) => `${t} ${e.results[0][0].transcript}`.trim());
    r.onend = () => setListening(false);
    setListening(true);
    r.start();
  };

  const send = (extra: Record<string, unknown>) =>
    onRun(() => api.feedback(view.session_id, { choose_candidate: pick, rating: rating || undefined, text, ...extra }));

  return (
    <div className="grid items-start gap-5 lg:grid-cols-[1.4fr_1fr]">
      <div className="space-y-3">
        <CompareSlider before={api.imageUrl(view.session_id, view.current_id, 1600)} after={api.imageUrl(view.session_id, c.image_id, 1600)} afterLabel={c.label} />
        <div className="grid grid-cols-3 gap-3">
          {candidates.map((cand, i) => (
            <button key={cand.image_id} onClick={() => setPick(i)} aria-pressed={pick === i}
              className={cx("overflow-hidden rounded-2xl border-2 text-left transition", pick === i ? "border-sun" : "border-transparent opacity-80 hover:opacity-100")}>
              <img src={api.imageUrl(view.session_id, cand.image_id, 420)} alt={cand.label} className="aspect-[4/3] w-full bg-dusk-950 object-cover" />
              <span className="flex items-center justify-between bg-dusk-800 px-3 py-2 text-xs">
                <span>{cand.label}</span>
                <span className={cand.critic.passes ? "text-mint" : "text-alarm"}>{cand.critic.quality_gain >= 0 ? "+" : ""}{cand.critic.quality_gain}</span>
              </span>
            </button>
          ))}
        </div>
      </div>
      <div className="pane flex flex-col gap-4 p-5">
        <div>
          <p className="text-sm text-haze">What changed</p>
          <p className="mt-1">{c.what_changed}</p>
          <div className="mt-3 grid grid-cols-2 gap-3 text-sm">
            <div className="rounded-xl bg-dusk-950/50 p-3"><p className="text-haze">Quality</p><p className="display text-3xl tabular-nums">{c.critic.quality}</p></div>
            <div className="rounded-xl bg-dusk-950/50 p-3"><p className="text-haze">Identity kept</p><p className="display text-3xl tabular-nums">{c.critic.identity == null ? "n/a" : `${Math.round(c.critic.identity * 100)}%`}</p></div>
          </div>
          {c.critic.reasons.map((r) => <p key={r} className="mt-2 text-xs text-rose">{r}</p>)}
        </div>
        <details className="rounded-xl bg-dusk-950/40 p-3 text-sm">
          <summary className="cursor-pointer text-haze">How the agents chose skills ({plan.steps.length} steps{plan.uses_cloud ? ", cloud used" : ", all on-device"})</summary>
          <ol className="mt-3 space-y-2">
            {plan.steps.map((s, i) => (
              <li key={s.task} className="flex gap-3">
                <span className="tabular-nums text-haze">{i + 1}</span>
                <span className="flex-1">
                  <span className="flex items-center gap-2">{s.label} {s.tier === "cloud" ? <Cloud size={13} className="text-rose" /> : <Cpu size={13} className="text-mint" />}</span>
                  <span className="block text-xs text-haze">{s.skill_name}. {s.reasons[s.reasons.length - 1]}</span>
                </span>
              </li>
            ))}
            {plan.skipped.map((s) => <li key={s.task} className="text-xs text-rose">Skipped {s.label}: {s.reasons[s.reasons.length - 1]}</li>)}
          </ol>
        </details>
        <div>
          <p className="mb-2 text-sm text-haze">How does it look?</p>
          <div className="flex gap-1" role="radiogroup" aria-label="Rating">
            {[1, 2, 3, 4, 5].map((n) => (
              <button key={n} role="radio" aria-checked={rating === n} aria-label={`${n} stars`} onClick={() => setRating(n)}>
                <Star size={26} className={n <= rating ? "fill-sun text-sun" : "text-dusk-600"} />
              </button>
            ))}
          </div>
        </div>
        <div className="relative">
          <textarea className={cx(inputCls, "h-24 resize-none pr-12")} placeholder="Tell the agent: brighter face, keep the sky, warmer tones" value={text} onChange={(e) => setText(e.target.value)} aria-label="Feedback" />
          <button onClick={listen} aria-label="Speak your feedback" className={cx("absolute bottom-3 right-3 rounded-full p-2", listening ? "bg-rose text-dusk-900" : "bg-dusk-700 text-haze hover:text-paper")}><Mic size={16} /></button>
        </div>
        <AnimatePresence>
          {view.suggest_finish && (
            <motion.p initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="rounded-xl bg-mint/10 p-3 text-sm text-mint">Looks great. Want to finish here?</motion.p>
          )}
        </AnimatePresence>
        <div className="mt-auto flex flex-wrap gap-3">
          <Button variant="quiet" onClick={() => send({ reject: true })} disabled={busy}>Discard this round</Button>
          {c.critic.passes ? (
            <>
              <Button variant="ghost" onClick={() => send({ end_session: true })} disabled={busy}>Keep and finish</Button>
              <Button variant="sun" className="flex-1" onClick={() => send({})} loading={busy}>Keep and refine more</Button>
            </>
          ) : (
            <p className="w-full rounded-xl bg-rose/10 p-3 text-sm text-rose">
              The quality check blocked this version because it changed how you look too much. Pick another version, or describe what to change and discard this round.
            </p>
          )}
        </div>
      </div>
    </div>
  );
}

/* -------------------------------------------------------------------- done */
function DoneStage({ view }: { view: SessionView }) {
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [fmt, setFmt] = useState("JPEG");
  const [up, setUp] = useState("1");
  const [badge, setBadge] = useState(true);
  const variants = view.story?.variants ?? [];
  const dream = Boolean(variants[0]?.platforms.instagram?.hashtags?.includes("#DreamScene"));

  const saveToVault = async () => {
    if (!vault.isUnlocked()) return toast("Unlock your vault first (Vault tab).", "error");
    const blob = await (await fetch(api.imageUrl(view.session_id, view.current_id))).blob();
    await vault.putBlob(`image:${Date.now()}`, blob);
    toast("Saved to your encrypted vault on this device.");
  };

  return (
    <div className="grid items-start gap-5 lg:grid-cols-[1.4fr_1fr]">
      <CompareSlider before={api.imageUrl(view.session_id, view.original_id, 1600)} after={api.imageUrl(view.session_id, view.current_id, 1600)} beforeLabel="Original" afterLabel="Lumina" />
      <div className="pane space-y-5 p-5">
        <div>
          <h2 className="font-semibold">Your story</h2>
          {variants[0] ? (
            <>
              <p className="mt-2 whitespace-pre-line text-haze">{variants[0].platforms.instagram?.caption}</p>
              <p className="mt-2 text-sm text-sun">{variants[0].platforms.instagram?.hashtags?.join(" ")}</p>
            </>
          ) : <p className="text-haze">No story generated.</p>}
        </div>
        <Button variant="sun" className="w-full" onClick={() => setOpen(true)}><Share2 size={16} /> Share to Instagram, Facebook, WhatsApp, LinkedIn</Button>
        <div className="space-y-3 rounded-2xl border border-paper/10 p-4">
          <p className="font-medium">Export</p>
          <div className="flex flex-wrap gap-3">
            <Segmented label="Format" value={fmt} onChange={setFmt} options={["JPEG", "PNG", "WEBP"].map((f) => ({ value: f, label: f }))} />
            <Segmented label="Size" value={up} onChange={setUp} options={[{ value: "1", label: "Original" }, { value: "2", label: "2×" }, { value: "4", label: "4×" }]} />
          </div>
          <Toggle checked={badge} onChange={setBadge} label="Visible AI-edited badge" hint="Provenance metadata is always embedded." />
          <div className="flex gap-3">
            <a className="inline-flex flex-1 items-center justify-center gap-2 rounded-[var(--radius-control)] border border-paper/10 bg-dusk-700/60 px-4 py-2.5 text-sm hover:bg-dusk-600"
              href={api.exportUrl(view.session_id, view.current_id, fmt, Number(up), badge)}><Download size={16} /> Download</a>
            <Button onClick={saveToVault}>Save to vault</Button>
          </div>
        </div>
        <p className="text-xs text-haze">Your working copies are deleted from our servers {view.ttl_minutes} minutes after you stop editing.</p>
      </div>
      <PublishSheet open={open} onClose={() => setOpen(false)} sessionId={view.session_id} imageId={view.current_id} variants={variants} label={dream ? "dream_scene" : "ai_edited"} />
    </div>
  );
}

/* --------------------------------------------------------------- versions */
function VersionStrip({ view, busy, onRun }: { view: SessionView; busy: boolean; onRun: (fn: () => Promise<SessionView>) => void }) {
  if (view.versions.length < 2) return null;
  const canCheckout = view.stage === "feedback";
  return (
    <div className="pane p-4">
      <p className="mb-3 flex items-center gap-2 text-sm text-haze"><History size={16} /> Versions{canCheckout ? ". Pick one to branch from it." : ""}</p>
      <div className="flex gap-3 overflow-x-auto pb-1">
        {view.versions.map((v) => (
          <button key={v.id} disabled={!canCheckout || busy} title={v.summary}
            onClick={() => onRun(() => api.feedback(view.session_id, { checkout_version: v.id }))}
            className={cx("w-28 shrink-0 overflow-hidden rounded-xl border-2 text-left", v.id === view.current_id ? "border-sun" : "border-transparent")}>
            <img src={api.imageUrl(view.session_id, v.id, 240)} alt={v.label} className="aspect-square w-full object-cover" />
            <span className="block truncate bg-dusk-800 px-2 py-1 text-xs">{v.label}{v.quality ? `, ${Math.round(v.quality)}` : ""}</span>
          </button>
        ))}
      </div>
    </div>
  );
}
