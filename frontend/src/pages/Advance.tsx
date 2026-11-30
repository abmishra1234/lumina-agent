import { HeartHandshake, Printer, ShieldCheck, Sparkles } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { CompareSlider } from "../components/CompareSlider";
import { Dropzone } from "../components/Dropzone";
import { PublishSheet } from "../components/PublishSheet";
import { Button, Field, Modal, Segmented, Toggle, cx, inputCls, useToast } from "../components/ui";
import { api } from "../lib/api";
import { useApp } from "../lib/app-context";
import type { GapReport } from "../lib/types";
import { vault } from "../lib/vault";

type Kind = "men" | "women" | "neutral";
type Level = "subtle" | "balanced" | "realistic_max";
const LEVELS: { value: Level; label: string }[] = [
  { value: "subtle", label: "Subtle" },
  { value: "balanced", label: "Balanced" },
  { value: "realistic_max", label: "Realistic max" },
];
const CLASS_TONE: Record<string, string> = { A: "bg-mint/15 text-mint", B: "bg-sun/15 text-sun", C: "bg-paper/10 text-haze" };

export default function Advance({ go }: { go: (p: string) => void }) {
  const toast = useToast();
  const { unlocked } = useApp();
  const [step, setStep] = useState<"consent" | "features" | "result">("consent");
  const [age, setAge] = useState("");
  const [kind, setKind] = useState<Kind>("neutral");
  const [consent, setConsent] = useState(false);
  const [cloud, setCloud] = useState(false);
  const [photo, setPhoto] = useState<File | null>(null);
  const [selfie, setSelfie] = useState<File | null>(null);
  const [session, setSession] = useState<any>(null);
  const [picked, setPicked] = useState<Record<string, Level>>({});
  const [useMetrics, setUseMetrics] = useState(false);
  const [result, setResult] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [view, setView] = useState<"compare" | "heat" | "timeline">("compare");
  const [month, setMonth] = useState(3);
  const [publish, setPublish] = useState(false);

  useEffect(() => {
    if (unlocked) vault.getBlob("enrolled_selfie").then((b) => b && setSelfie(new File([b], "selfie.jpg", { type: b.type })));
  }, [unlocked]);

  const begin = async () => {
    if (!photo) return;
    setBusy(true);
    try {
      const s = await api.advanceStart(photo, selfie, { age: Number(age), consent, kind, cloud });
      if (selfie && vault.isUnlocked()) await vault.putBlob("enrolled_selfie", selfie);
      if (cloud && vault.isUnlocked()) await vault.logConsent({ purpose: "Advance Mode transformation", items: ["photo", "selfie"], destination: "Lumina ephemeral cloud (deleted ≤15 min)" });
      setSession(s);
      setStep("features");
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setBusy(false);
    }
  };

  const transform = async () => {
    setBusy(true);
    try {
      const profile = useMetrics && vault.isUnlocked() ? await vault.get<Record<string, any>>("profile", {}) : {};
      const allowed = Object.fromEntries(Object.entries(profile).filter(([k]) => ["sex", "height_cm", "weight_kg", "waist_cm"].includes(k) && profile[`${k}__cloud`]));
      const r = await api.advanceTransform(session.session_id, { features: Object.entries(picked).map(([id, level]) => ({ id, level })), profile: allowed });
      setResult(r);
      setStep("result");
      if (vault.isUnlocked()) await vault.put("last_gap_report", r.gap_report);
      sessionStorage.setItem("lumina-gap", JSON.stringify(r.gap_report));
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setBusy(false);
    }
  };

  const areas = useMemo(() => {
    const g: Record<string, any[]> = {};
    for (const f of session?.catalogue ?? []) (g[f.area] ??= []).push(f);
    return g;
  }, [session]);

  if (step === "consent")
    return (
      <section className="grid gap-8 py-4 lg:grid-cols-[1fr_1.1fr]">
        <div>
          <h1 className="display text-5xl md:text-6xl">See the goal you're working toward.</h1>
          <p className="mt-5 max-w-[54ch] text-lg text-haze">
            Advance Mode creates a realistic goal version of you, such as groomed brows, a fresher face or a stronger core, limited to what a healthy adult can reach in about 6–12 months.
            Then it shows the gap and builds a plan to close it.
          </p>
          <ul className="mt-6 space-y-3 text-sm text-haze">
            <li className="flex gap-3"><ShieldCheck className="shrink-0 text-mint" size={18} />Only for adults, and only for your own photo. One person, matched to your selfie.</li>
            <li className="flex gap-3"><ShieldCheck className="shrink-0 text-mint" size={18} />No extreme presets. Clothing always stays on, and results are labelled as an AI-transformed goal image.</li>
            <li className="flex gap-3"><ShieldCheck className="shrink-0 text-mint" size={18} />Your photos and body data stay on this device unless you allow cloud processing for this session.</li>
          </ul>
        </div>
        <div className="pane space-y-5 p-6">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Your age"><input className={inputCls} inputMode="numeric" value={age} onChange={(e) => setAge(e.target.value.replace(/\D/g, ""))} placeholder="e.g. 32" /></Field>
            <Field label="Show options for">
              <Segmented label="Catalogue" value={kind} onChange={setKind} options={[{ value: "men", label: "Men" }, { value: "women", label: "Women" }, { value: "neutral", label: "Everyone" }]} />
            </Field>
          </div>
          {photo ? (
            <div className="flex items-center gap-4 rounded-2xl bg-dusk-950/50 p-3">
              <img src={URL.createObjectURL(photo)} alt="Your photo" className="size-20 rounded-xl object-cover" />
              <div className="text-sm"><p>{photo.name}</p><button className="text-haze underline" onClick={() => setPhoto(null)}>Choose another</button></div>
            </div>
          ) : <Dropzone compact onFile={setPhoto}><p className="font-semibold">Your full or half-body photo</p></Dropzone>}
          <Field label="Selfie for likeness check" hint={selfie ? "Using your enrolled selfie from the vault." : "Optional but recommended. It's kept only in your vault on this device."}>
            <input type="file" accept="image/*" capture="user" className="text-sm text-haze file:mr-3 file:rounded-full file:border-0 file:bg-dusk-700 file:px-4 file:py-2 file:text-paper" onChange={(e) => setSelfie(e.target.files?.[0] ?? null)} />
          </Field>
          <Toggle checked={cloud} onChange={setCloud} label="Allow cloud generation for this session" hint="Body and face refinements need the generative model. Without it, only skin and under-eye refreshes run on-device." />
          <label className="flex items-start gap-3 rounded-2xl border border-paper/10 p-4 text-sm">
            <input type="checkbox" className="mt-1 size-4 accent-[var(--color-sun)]" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
            <span>I'm 18 or older. This is a photo of me, and I consent to creating an AI-transformed goal image for this session only.</span>
          </label>
          <Button variant="sun" className="w-full" onClick={begin} loading={busy} disabled={!photo || !consent || !age}>Continue</Button>
        </div>
      </section>
    );

  if (step === "features")
    return (
      <section className="grid gap-5 lg:grid-cols-[1fr_1.3fr]">
        <div className="pane p-2"><img src={api.imageUrl(session.session_id, session.original_id, 1200)} alt="Your photo" className="max-h-[72dvh] w-full rounded-[18px] object-contain" /></div>
        <div className="pane flex max-h-[80dvh] flex-col p-5">
          <h2 className="display text-3xl">Choose what to refine</h2>
          <p className="mt-1 text-sm text-haze">Up to 8 features. "Realistic max" is the highest level offered.</p>
          <div className="mt-4 flex-1 space-y-4 overflow-y-auto pr-1">
            {Object.entries(areas).map(([area, feats]) => (
              <div key={area}>
                <p className="mb-2 text-xs text-haze">{area}</p>
                <div className="space-y-2">
                  {feats.map((f) => {
                    const on = f.id in picked;
                    return (
                      <div key={f.id} className={cx("flex flex-wrap items-center justify-between gap-3 rounded-2xl border p-3", on ? "border-sun/50 bg-sun/[.06]" : "border-paper/10")}>
                        <button className="flex items-center gap-3 text-left" aria-pressed={on}
                          onClick={() => setPicked((p) => (on ? Object.fromEntries(Object.entries(p).filter(([k]) => k !== f.id)) : Object.keys(p).length < 8 ? { ...p, [f.id]: "balanced" } : p))}>
                          <span className={cx("grid size-5 place-items-center rounded-md border text-[10px]", on ? "border-sun bg-sun text-dusk-900" : "border-paper/30")}>{on && "✓"}</span>
                          <span>{f.label}</span>
                          <span className={cx("rounded-full px-2 py-0.5 text-[11px]", CLASS_TONE[f.class])} title="Achievability">{f.class === "A" ? "Lifestyle" : f.class === "B" ? "With a pro" : "Photo only"}</span>
                        </button>
                        {on && <Segmented label={`${f.label} level`} value={picked[f.id]} options={LEVELS} onChange={(v) => setPicked((p) => ({ ...p, [f.id]: v }))} />}
                      </div>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
          <div className="mt-4 space-y-3 border-t border-paper/10 pt-4">
            <Toggle checked={useMetrics} onChange={setUseMetrics} label="Use my measurements for better estimates" hint={unlocked ? "Only fields you marked 'allow cloud' in your profile are sent." : "Unlock your vault and add your profile in the Coach tab first."} />
            <Button variant="sun" className="w-full" onClick={transform} loading={busy} disabled={!Object.keys(picked).length}><Sparkles size={16} /> Create my goal image</Button>
          </div>
        </div>
      </section>
    );

  const gap: GapReport = result.gap_report;
  const sid = session.session_id;
  return (
    <section className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="display text-4xl md:text-5xl">Your goal, and the path to it</h1>
          <p className="mt-2 text-haze">Estimated {gap.overall_weeks[0]}–{gap.overall_weeks[1]} weeks of consistent effort for the lifestyle-achievable changes.</p>
        </div>
        <div className="flex gap-2">
          <Button onClick={() => window.print()}><Printer size={16} /> Save report as PDF</Button>
          <Button onClick={() => setPublish(true)}>Share goal image</Button>
          <Button variant="sun" onClick={() => go("/coach")}>Build my plan</Button>
        </div>
      </div>
      <Modal open={Boolean(result.wellbeing_nudge)} onClose={() => setResult({ ...result, wellbeing_nudge: null })} title="A quick check-in">
        <p className="flex gap-3 text-haze"><HeartHandshake className="shrink-0 text-rose" />{result.wellbeing_nudge}</p>
        <p className="mt-4 text-sm text-haze">If thoughts about your body feel overwhelming, talking to someone you trust or a professional can really help.</p>
        <div className="mt-5 flex justify-end"><Button variant="sun" onClick={() => go("/coach")}>Open my plan</Button></div>
      </Modal>
      <div className="grid gap-5 lg:grid-cols-[1.3fr_1fr]">
        <div className="space-y-3">
          <Segmented label="View" value={view} onChange={setView} options={[{ value: "compare", label: "Side by side" }, { value: "timeline", label: "Timeline" }, { value: "heat", label: "Change map" }]} />
          {view === "compare" && <CompareSlider before={api.imageUrl(sid, result.original_id, 1400)} after={api.imageUrl(sid, result.goal_id, 1400)} beforeLabel="Today" afterLabel="Goal" />}
          {view === "heat" && <img src={api.imageUrl(sid, result.heatmap_id, 1400)} alt="Map of changed regions" className="max-h-[68dvh] w-full rounded-[var(--radius-pane)] bg-dusk-950 object-contain" />}
          {view === "timeline" && (
            <div className="space-y-3">
              <div className="relative overflow-hidden rounded-[var(--radius-pane)] bg-dusk-950">
                <img src={api.imageUrl(sid, result.original_id, 1400)} alt="Today" className="max-h-[64dvh] w-full object-contain" />
                <img src={api.imageUrl(sid, result.goal_id, 1400)} alt="Projected" className="absolute inset-0 h-full w-full object-contain transition-opacity duration-500" style={{ opacity: month / 12 }} />
                <span className="absolute left-3 top-3 rounded-full bg-dusk-950/70 px-3 py-1 text-xs">Month {month} (illustrative blend)</span>
              </div>
              <Segmented label="Month" value={String(month)} onChange={(v) => setMonth(Number(v))} options={[0, 3, 6, 12].map((m) => ({ value: String(m), label: m === 0 ? "Today" : m === 12 ? "Goal" : `Month ${m}` }))} />
            </div>
          )}
          <p className="text-xs text-haze">Labelled "AI-transformed goal image". This is a goal, not a result.</p>
        </div>
        <div className="pane max-h-[80dvh] overflow-y-auto p-5">
          <h2 className="font-semibold">Gap report</h2>
          <p className="mt-1 text-xs text-haze">{gap.disclosure}</p>
          <ul className="mt-4 space-y-3">
            {gap.features.map((f) => (
              <li key={f.feature_id} className="rounded-2xl bg-dusk-950/50 p-4">
                <div className="flex items-start justify-between gap-3">
                  <p className="font-medium">{f.feature}</p>
                  <span className={cx("shrink-0 rounded-full px-2 py-0.5 text-[11px]", CLASS_TONE[f.achievability])}>{f.achievability_text}</span>
                </div>
                <p className="mt-1 text-sm text-haze">{f.observed_change || f.change}</p>
                <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-sm">
                  {f.magnitude && Object.entries(f.magnitude).map(([k, v]) => (
                    <span key={k}><span className="text-haze">{k.replace(/_/g, " ")}: </span>{v[0]} to {v[1]}</span>
                  ))}
                  {f.time_weeks[1] > 0 && <span><span className="text-haze">time: </span>{f.time_weeks[0]}–{f.time_weeks[1]} weeks</span>}
                  {f.professional && <span><span className="text-haze">see: </span>{f.professional}</span>}
                </div>
              </li>
            ))}
          </ul>
        </div>
      </div>
      <PublishSheet open={publish} onClose={() => setPublish(false)} sessionId={sid} imageId={result.goal_id} label="ai_goal"
        variants={[{ tone: "fitness journey", alt_text: "AI-transformed goal image of the user", platforms: {
          instagram: { caption: "This is my AI goal image, not a result. Day one starts now.", hashtags: ["#AIGoalImage", "#FitnessJourney", "#AIEdited"] },
          facebook: { caption: "Made an AI goal image of where I want to be in a year. It's a goal, not a result. Wish me luck!" },
          whatsapp: { caption: "My AI goal image. Day one starts now 💪" },
          linkedin: { caption: "Setting a visible goal for my health this year. This AI goal image is a target, not a result. #AIGoalImage #Wellbeing" } } }]} />
    </section>
  );
}
