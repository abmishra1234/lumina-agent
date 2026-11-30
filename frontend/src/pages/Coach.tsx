import { CalendarPlus, Camera, ShoppingBag } from "lucide-react";
import { useEffect, useState } from "react";
import { PhotoPicker } from "../components/PhotoPicker";
import { VaultGate } from "../components/VaultGate";
import { Button, Field, Meter, Modal, Segmented, cx, inputCls, useToast } from "../components/ui";
import { api } from "../lib/api";
import type { CheckIn, CoachPlan, GapReport } from "../lib/types";
import { vault } from "../lib/vault";

type Profile = Record<string, any>;
const FIELDS: { key: string; label: string; type: "number" | "select"; options?: string[] }[] = [
  { key: "age", label: "Age", type: "number" },
  { key: "sex", label: "Body type for estimates", type: "select", options: ["female", "male", "neutral"] },
  { key: "height_cm", label: "Height (cm)", type: "number" },
  { key: "weight_kg", label: "Weight (kg)", type: "number" },
  { key: "waist_cm", label: "Waist (cm)", type: "number" },
  { key: "activity", label: "Daily activity", type: "select", options: ["sedentary", "light", "moderate", "active"] },
];

export default function Coach() {
  return (
    <VaultGate reason="Your body metrics, health answers and plan are personal. They stay encrypted on this device.">
      <CoachInner />
    </VaultGate>
  );
}

function CoachInner() {
  const toast = useToast();
  const [tab, setTab] = useState<"profile" | "plan" | "progress" | "shop">("profile");
  const [profile, setProfile] = useState<Profile>({ sex: "neutral", activity: "light", diet: "veg", equipment: "home", days: 4 });
  const [answers, setAnswers] = useState<Record<string, boolean>>({});
  const [questions, setQuestions] = useState<{ id: string; q: string }[]>([]);
  const [plan, setPlan] = useState<CoachPlan | null>(null);
  const [gap, setGap] = useState<GapReport | null>(null);
  const [checkins, setCheckins] = useState<CheckIn[]>([]);
  const [consentOpen, setConsentOpen] = useState(false);
  const [aiNarrative, setAiNarrative] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    (async () => {
      setProfile(await vault.get("profile", profile));
      setAnswers(await vault.get("parq", {}));
      setPlan(await vault.get<CoachPlan | null>("plan", null));
      setCheckins(await vault.get<CheckIn[]>("checkins", []));
      const g = (await vault.get<GapReport | null>("last_gap_report", null)) ?? JSON.parse(sessionStorage.getItem("lumina-gap") || "null");
      setGap(g);
      if (g && !(await vault.get("last_gap_report", null))) await vault.put("last_gap_report", g);
    })();
    api.screening().then((s) => setQuestions(s.questions)).catch(() => {});
  }, []);

  const saveProfile = async () => {
    await vault.put("profile", profile);
    await vault.put("parq", answers);
    toast("Saved in your vault.");
  };

  const buildPlan = async () => {
    setConsentOpen(false);
    setBusy(true);
    try {
      const sent = sharedFields(profile);
      const p = await api.coachPlan({ profile: sent, answers, gap_report: gap ?? {}, equipment: profile.equipment, diet: profile.diet, days_per_week: Number(profile.days) || 4, allow_ai_narrative: aiNarrative });
      await vault.logConsent({ purpose: "Compute 12-week plan (not stored)", items: Object.keys(sent).concat(aiNarrative ? ["gap summary → Claude"] : []), destination: "Lumina coach engine" });
      await vault.put("plan", p);
      setPlan(p);
      setTab("plan");
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="display text-5xl">Your transformation coach</h1>
          <p className="mt-2 max-w-[60ch] text-haze">Wellness guidance, not medical advice. Plans stay within safe limits and adapt to your check-ins.</p>
        </div>
        <Segmented label="Coach section" value={tab} onChange={setTab} options={[{ value: "profile", label: "About you" }, { value: "plan", label: "12-week plan" }, { value: "progress", label: "Progress" }, { value: "shop", label: "Gear" }]} />
      </div>

      {tab === "profile" && (
        <div className="grid gap-5 lg:grid-cols-2">
          <div className="pane space-y-4 p-6">
            <h2 className="font-semibold">About you</h2>
            <p className="text-sm text-haze">Each field has its own switch. Switched off, the field stays on this device and estimates are coarser.</p>
            {FIELDS.map((f) => (
              <div key={f.key} className="grid grid-cols-[1fr_auto] items-end gap-3">
                <Field label={f.label}>
                  {f.type === "number" ? (
                    <input className={inputCls} inputMode="decimal" value={profile[f.key] ?? ""} onChange={(e) => setProfile({ ...profile, [f.key]: e.target.value === "" ? "" : Number(e.target.value) })} />
                  ) : (
                    <select className={inputCls} value={profile[f.key]} onChange={(e) => setProfile({ ...profile, [f.key]: e.target.value })}>
                      {f.options!.map((o) => <option key={o} value={o}>{o}</option>)}
                    </select>
                  )}
                </Field>
                <button onClick={() => setProfile({ ...profile, [`${f.key}__cloud`]: !profile[`${f.key}__cloud`] })} aria-pressed={!!profile[`${f.key}__cloud`]}
                  className={cx("mb-0.5 rounded-full border px-3 py-2 text-xs", profile[`${f.key}__cloud`] ? "border-sun text-sun" : "border-paper/15 text-haze")}>
                  {profile[`${f.key}__cloud`] ? "Allow cloud" : "Keep local"}
                </button>
              </div>
            ))}
            <div className="grid gap-3 sm:grid-cols-3">
              <Field label="Food"><select className={inputCls} value={profile.diet} onChange={(e) => setProfile({ ...profile, diet: e.target.value })}>{["veg", "nonveg", "vegan", "jain"].map((d) => <option key={d}>{d}</option>)}</select></Field>
              <Field label="Train at"><select className={inputCls} value={profile.equipment} onChange={(e) => setProfile({ ...profile, equipment: e.target.value })}>{["home", "gym", "outdoor"].map((d) => <option key={d}>{d}</option>)}</select></Field>
              <Field label="Days per week"><select className={inputCls} value={profile.days} onChange={(e) => setProfile({ ...profile, days: Number(e.target.value) })}>{[2, 3, 4, 5, 6].map((d) => <option key={d}>{d}</option>)}</select></Field>
            </div>
          </div>
          <div className="pane space-y-4 p-6">
            <h2 className="font-semibold">Health screening</h2>
            <p className="text-sm text-haze">A few safety questions before we plan anything. A yes keeps your plan gentle and we'll suggest checking with a doctor.</p>
            <ul className="space-y-2">
              {questions.map((q) => (
                <li key={q.id} className="flex items-center justify-between gap-4 rounded-xl bg-dusk-950/40 p-3 text-sm">
                  <span>{q.q}</span>
                  <Segmented label={q.q} value={answers[q.id] ? "yes" : "no"} onChange={(v) => setAnswers({ ...answers, [q.id]: v === "yes" })} options={[{ value: "no", label: "No" }, { value: "yes", label: "Yes" }]} />
                </li>
              ))}
            </ul>
            <p className="text-sm text-haze">{gap ? `Using your latest gap report (${gap.features.length - 1} features).` : "No goal image yet. You can still build a general plan, or create one in Advance Mode."}</p>
            <div className="flex gap-3">
              <Button onClick={saveProfile}>Save</Button>
              <Button variant="sun" className="flex-1" onClick={() => setConsentOpen(true)} loading={busy}>Build my 12-week plan</Button>
            </div>
          </div>
        </div>
      )}
      <Modal open={consentOpen} onClose={() => setConsentOpen(false)} title="Send for plan calculation?">
        <p className="text-haze">
          To compute safe targets we'll send only the fields you set to "Allow cloud": {Object.keys(sharedFields(profile)).join(", ") || "none (the plan will use general defaults)"}.
          Lumina's coach engine calculates in memory and stores nothing.
        </p>
        <label className="mt-4 flex items-start gap-3 text-sm">
          <input type="checkbox" className="mt-1 accent-[var(--color-sun)]" checked={aiNarrative} onChange={(e) => setAiNarrative(e.target.checked)} />
          <span>Also let the AI coach write a personalised explanation. Only a feature summary is shared, never photos or numbers.</span>
        </label>
        <div className="mt-6 flex justify-end gap-3"><Button onClick={() => setConsentOpen(false)}>Cancel</Button><Button variant="sun" onClick={buildPlan}>Send and build plan</Button></div>
      </Modal>

      {tab === "plan" && (plan ? <PlanView plan={plan} /> : <Empty text="Build your plan from the About you section." />)}
      {tab === "progress" && (plan ? <Progress plan={plan} gap={gap} checkins={checkins} setCheckins={setCheckins} /> : <Empty text="Progress tracking starts once you have a plan." />)}
      {tab === "shop" && <Shop plan={plan} gap={gap} profile={profile} />}
    </section>
  );
}

/** Field-level consent (FR-PRV-04): only fields switched to "Allow cloud" ever leave the device. */
const sharedFields = (profile: Profile) =>
  Object.fromEntries(FIELDS.filter((f) => profile[`${f.key}__cloud`]).map((f) => [f.key, profile[f.key]]).filter(([, v]) => v !== undefined && v !== ""));

const Empty = ({ text }: { text: string }) => <div className="pane p-10 text-center text-haze">{text}</div>;

function PlanView({ plan }: { plan: CoachPlan }) {
  const [week, setWeek] = useState(1);
  const w = plan.weeks[week - 1];
  const t = plan.targets;
  const ics = async () => {
    const blob = await api.coachIcs({ plan });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "lumina-plan.ics";
    a.click();
  };
  return (
    <div className="space-y-5">
      {plan.screening.message && <p className="rounded-2xl bg-rose/10 p-4 text-rose">{plan.screening.message}</p>}
      <div className="pane p-6">
        <p className="max-w-[70ch] text-lg">{plan.narrative.summary}</p>
        <p className="mt-2 text-sun">{plan.narrative.motivation}</p>
        <dl className="mt-6 grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-6">
          {[["Calories", `${t.calories} kcal`], ["Protein", `${t.protein_g} g`], ["Water", `${t.water_l} L`], ["Steps", t.steps], ["Sleep", `${t.sleep_h} h`], ["Max loss", `${t.max_weekly_loss_kg} kg/wk`]].map(([k, v]) => (
            <div key={k as string}><dt className="text-sm text-haze">{k}</dt><dd className="display text-2xl tabular-nums">{v}</dd></div>
          ))}
        </dl>
        {t.notes?.map((n: string) => <p key={n} className="mt-3 text-sm text-haze">{n}</p>)}
      </div>
      <div className="grid gap-5 lg:grid-cols-[1.4fr_1fr]">
        <div className="pane p-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="font-semibold">Week {week}: {w.phase}</h2>
            <Button variant="quiet" onClick={ics}><CalendarPlus size={16} /> Add to calendar</Button>
          </div>
          <div className="mt-3 flex gap-1 overflow-x-auto pb-1" role="tablist" aria-label="Weeks">
            {plan.weeks.map((x) => (
              <button key={x.week} role="tab" aria-selected={x.week === week} onClick={() => setWeek(x.week)}
                className={cx("size-9 shrink-0 rounded-full text-sm tabular-nums", x.week === week ? "bg-sun text-dusk-900 font-semibold" : "bg-dusk-950/50 text-haze")}>{x.week}</button>
            ))}
          </div>
          <div className="mt-4 grid gap-3 md:grid-cols-2">
            {w.sessions.map((s) => (
              <div key={s.day} className="rounded-2xl bg-dusk-950/50 p-4">
                <p className="font-medium">Session {s.day}: {s.type}</p>
                <ul className="mt-2 space-y-1 text-sm text-haze">{s.items.map((i) => <li key={i}>{i}</li>)}</ul>
              </div>
            ))}
          </div>
          {w.milestones.length > 0 && (
            <div className="mt-4 rounded-2xl border border-sun/30 p-4">
              <p className="text-sm text-sun">Milestones this week</p>
              <ul className="mt-1 space-y-1 text-sm">{w.milestones.map((m) => <li key={m}>{m}</li>)}</ul>
            </div>
          )}
        </div>
        <div className="space-y-5">
          <div className="pane p-5">
            <h2 className="font-semibold">Meals ({plan.diet})</h2>
            {Object.entries(plan.meals).map(([slot, opts]) => (
              <div key={slot} className="mt-3"><p className="text-sm capitalize text-haze">{slot}</p><p className="text-sm">{opts.join(" or ")}</p></div>
            ))}
          </div>
          {plan.grooming.length > 0 && (
            <div className="pane p-5">
              <h2 className="font-semibold">Grooming and skin</h2>
              <ul className="mt-2 space-y-2 text-sm">{plan.grooming.map((g) => <li key={g.feature}><span className="text-haze">{g.feature}: </span>{g.tip}</li>)}</ul>
            </div>
          )}
          <div className="pane p-5 text-sm text-haze">
            <h2 className="mb-2 font-semibold text-paper">Safety limits</h2>
            <ul className="space-y-1">{plan.safety.map((s) => <li key={s}>{s}</li>)}</ul>
          </div>
        </div>
      </div>
    </div>
  );
}

function Spark({ values }: { values: number[] }) {
  if (values.length < 2) return null;
  const min = Math.min(...values), max = Math.max(...values), span = max - min || 1;
  const pts = values.map((v, i) => `${(i / (values.length - 1)) * 300},${90 - ((v - min) / span) * 80}`).join(" ");
  return (
    <svg viewBox="0 0 300 100" className="h-28 w-full" role="img" aria-label="Weight trend">
      <polyline points={pts} fill="none" stroke="var(--color-sun)" strokeWidth="3" strokeLinejoin="round" strokeLinecap="round" />
      {values.map((v, i) => <circle key={i} cx={(i / (values.length - 1)) * 300} cy={90 - ((v - min) / span) * 80} r="4" fill="var(--color-paper)" />)}
    </svg>
  );
}

function Progress({ plan, gap, checkins, setCheckins }: { plan: CoachPlan; gap: GapReport | null; checkins: CheckIn[]; setCheckins: (c: CheckIn[]) => void }) {
  const toast = useToast();
  const [form, setForm] = useState<CheckIn>({ date: new Date().toISOString().slice(0, 10), sessions_done: plan.days_per_week });
  const [report, setReport] = useState<any>(null);
  const [photo, setPhoto] = useState<File | null>(null);
  const [photosVersion, setPhotosVersion] = useState(0);
  const [saving, setSaving] = useState(false);
  const add = async () => {
    setSaving(true);
    try {
      const next = [...checkins.filter((c) => c.date !== form.date), form].sort((a, b) => a.date.localeCompare(b.date));
      await vault.put("checkins", next);
      if (photo) {
        await vault.putBlob(`checkin:${form.date}`, photo);
        setPhoto(null);
        setPhotosVersion((v) => v + 1);
      }
      setCheckins(next);
      toast(photo ? "Check-in and photo saved on this device." : "Check-in saved on this device.");
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setSaving(false);
    }
  };
  const run = async () => setReport(await api.coachProgress({ plan, checkins, gap_report: gap ?? {} }));
  return (
    <div className="grid gap-5 lg:grid-cols-[1fr_1.3fr]">
      <div className="pane space-y-4 p-6">
        <h2 className="font-semibold">Weekly check-in</h2>
        <p className="text-sm text-haze">Use the same spot, light and distance each week: phone at chest height, about 2 metres away, facing a window.</p>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Date"><input type="date" className={inputCls} value={form.date} onChange={(e) => setForm({ ...form, date: e.target.value })} /></Field>
          <Field label="Sessions done"><input className={inputCls} inputMode="numeric" value={form.sessions_done} onChange={(e) => setForm({ ...form, sessions_done: Number(e.target.value) || 0 })} /></Field>
          <Field label="Weight (kg)"><input className={inputCls} inputMode="decimal" value={form.weight_kg ?? ""} onChange={(e) => setForm({ ...form, weight_kg: Number(e.target.value) || undefined })} /></Field>
          <Field label="Waist (cm)"><input className={inputCls} inputMode="decimal" value={form.waist_cm ?? ""} onChange={(e) => setForm({ ...form, waist_cm: Number(e.target.value) || undefined })} /></Field>
        </div>
        <PhotoPicker label="Progress photo (optional)" guide="body" file={photo} onFile={setPhoto} cameraTitle="This week's progress photo"
          hint="Use the 3s timer and the same pose each week so photos line up. Photos stay encrypted on this device." />
        <Button variant="sun" className="w-full" onClick={add} loading={saving}>{photo ? <><Camera size={16} /> Save check-in with photo</> : "Save check-in"}</Button>
        <ul className="space-y-1 text-sm text-haze">{checkins.slice(-6).reverse().map((c) => <li key={c.date}>{c.date}: {c.weight_kg ?? "–"} kg, {c.waist_cm ?? "–"} cm, {c.sessions_done} sessions</li>)}</ul>
      </div>
      <div className="pane p-6">
        <div className="flex items-center justify-between"><h2 className="font-semibold">Progress report</h2><Button onClick={run} disabled={!checkins.length}>Update report</Button></div>
        <PhotoTimeline version={photosVersion} />
        {!report ? <p className="mt-6 text-haze">{checkins.length ? "Select Update report to see your trends." : "Save at least one check-in, then update your report."}</p> : report.message ? <p className="mt-6 text-haze">{report.message}</p> : (
          <div className="mt-4 space-y-5">
            <Spark values={report.weight_trend.map((w: any) => w.weight_kg).filter(Boolean)} />
            <div className="grid grid-cols-3 gap-4">
              <div><p className="text-sm text-haze">Adherence</p><p className="display text-3xl">{report.adherence_pct}%</p></div>
              <div><p className="text-sm text-haze">Weekly change</p><p className="display text-3xl">{report.weekly_rate_kg ?? "–"} kg</p></div>
              <div><p className="text-sm text-haze">Weeks tracked</p><p className="display text-3xl">{report.weeks_tracked}</p></div>
            </div>
            <div className="space-y-2">{report.gap_closure.map((g: any) => (
              <div key={g.feature}><div className="flex justify-between text-sm"><span>{g.feature}</span><span className="tabular-nums text-haze">{g.closure_pct}%</span></div><Meter value={g.closure_pct} tone="mint" /></div>
            ))}</div>
            <p className="text-mint">{report.wins.join(". ")}.</p>
            <p className="rounded-2xl bg-sun/10 p-4 text-sun">{report.next_action}</p>
          </div>
        )}
      </div>
    </div>
  );
}

/** Check-in photos from the vault: first vs latest, plus a dated strip. */
function PhotoTimeline({ version }: { version: number }) {
  const [photos, setPhotos] = useState<{ date: string; url: string }[]>([]);
  const [sel, setSel] = useState<string | null>(null);
  useEffect(() => {
    let urls: string[] = [];
    let cancelled = false;
    (async () => {
      const keys = (await vault.keys()).filter((k) => k.startsWith("checkin:")).sort();
      const out: { date: string; url: string }[] = [];
      for (const k of keys) {
        const b = await vault.getBlob(k);
        if (b) out.push({ date: k.slice(8), url: URL.createObjectURL(b) });
      }
      urls = out.map((p) => p.url);
      if (cancelled) return urls.forEach(URL.revokeObjectURL);
      setPhotos(out);
    })();
    return () => { cancelled = true; urls.forEach(URL.revokeObjectURL); };
  }, [version]);
  if (!photos.length) return null;
  const first = photos[0];
  const latest = photos.find((p) => p.date === sel) ?? photos[photos.length - 1];
  const fmt = (d: string) => new Date(`${d}T00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  return (
    <div className="mt-4 space-y-3">
      <p className="text-sm text-haze">Progress photos</p>
      <div className="grid grid-cols-2 gap-3">
        {(photos.length > 1 ? [["Start", first], [latest === first ? "Start" : "Latest", latest]] as const : [["Start", first]] as const).map(([label, p], i) => (
          <figure key={i} className="overflow-hidden rounded-2xl bg-dusk-950">
            <img src={p.url} alt={`Progress photo ${fmt(p.date)}`} className="aspect-[3/4] w-full object-cover" />
            <figcaption className="px-3 py-2 text-xs"><span className="font-semibold">{label}</span> <span className="text-haze">· {fmt(p.date)}</span></figcaption>
          </figure>
        ))}
      </div>
      {photos.length > 2 && (
        <div className="flex gap-2 overflow-x-auto pb-1" role="list" aria-label="All progress photos">
          {photos.map((p) => (
            <button key={p.date} role="listitem" onClick={() => setSel(p.date)} aria-pressed={p.date === latest.date}
              className={cx("shrink-0 overflow-hidden rounded-xl border-2", p.date === latest.date ? "border-sun" : "border-transparent")}>
              <img src={p.url} alt={fmt(p.date)} className="size-14 object-cover" />
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function Shop({ plan, gap, profile }: { plan: CoachPlan | null; gap: GapReport | null; profile: Profile }) {
  const [budget, setBudget] = useState(3000);
  const [data, setData] = useState<any>(null);
  useEffect(() => {
    api.products({ features: gap?.features.map((f) => f.feature_id) ?? [], equipment: plan?.equipment ?? profile.equipment, diet: plan?.diet ?? profile.diet, budget_inr: budget }).then(setData).catch(() => {});
  }, [budget, plan, gap]);
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-4">
        <span className="text-sm text-haze">Budget up to ₹{budget.toLocaleString("en-IN")}</span>
        <input type="range" min={300} max={10000} step={100} value={budget} onChange={(e) => setBudget(Number(e.target.value))} aria-label="Budget" className="w-64" />
      </div>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {data?.products.map((p: any) => (
          <article key={p.id} className="pane flex flex-col p-5">
            <span className={cx("self-start rounded-full px-2 py-0.5 text-[11px]", p.label === "Sponsored" ? "bg-rose/15 text-rose" : p.label === "Own brand" ? "bg-mint/15 text-mint" : "bg-paper/10 text-haze")}>{p.label}</span>
            <h3 className="mt-3 font-semibold">{p.name}</h3>
            <p className="mt-1 text-sm text-haze">{p.partner}{p.fssai ? `, FSSAI ${p.fssai}` : ""}</p>
            <p className="display mt-4 text-2xl">₹{p.price_inr.toLocaleString("en-IN")}</p>
            <a href={p.url} target="_blank" rel="noopener noreferrer sponsored" className="mt-4 inline-flex items-center gap-2 text-sm text-sun hover:underline"><ShoppingBag size={14} /> View at partner</a>
          </article>
        ))}
      </div>
      {data && <p className="text-sm text-haze">{data.disclosure}</p>}
    </div>
  );
}
