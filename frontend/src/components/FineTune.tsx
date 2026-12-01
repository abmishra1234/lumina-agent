import { Cloud, Cpu, Loader2, RotateCcw, SlidersHorizontal } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../lib/api";
import { useApp } from "../lib/app-context";
import type { Candidate, Plan, PreviewResult, StepAdjustment } from "../lib/types";
import { Button, cx, useToast } from "./ui";

const pct = (v: number) => `${Math.round(v * 100)}%`;

function defaults(plan: Plan, cand: Candidate): StepAdjustment[] {
  const scale = cand.scale ?? 1;
  return plan.steps.map((s, index) => ({ index, enabled: true, strength: Math.min(1, Math.max(0.05, (s.strength ?? 0.65) * scale)), controls: {} }));
}

function Slider({ label, value, min, max, onChange, disabled }: { label: string; value: number; min: number; max: number; onChange: (v: number) => void; disabled?: boolean }) {
  return (
    <label className={cx("block text-xs", disabled && "opacity-40")}>
      <span className="flex justify-between text-haze"><span>{label}</span><span className="tabular-nums text-paper">{pct(value)}</span></span>
      <input type="range" min={min} max={max} step={0.05} value={value} disabled={disabled}
        onChange={(e) => onChange(Number(e.target.value))} className="mt-1 w-full accent-sun" aria-label={label} />
    </label>
  );
}

/**
 * Adjust a rendered round before keeping it: switch steps off, change their strength and
 * skill-specific controls, and see a live preview. Nothing is committed until "Keep".
 */
export function FineTune({ sessionId, plan, candidateIndex, candidate, busy, onPreview, onKeep }: {
  sessionId: string;
  plan: Plan;
  candidateIndex: number;
  candidate: Candidate;
  busy: boolean;
  onPreview: (p: PreviewResult | null) => void;
  onKeep: (imageId: string) => void;
}) {
  const { caps } = useApp();
  const toast = useToast();
  const initial = useMemo(() => defaults(plan, candidate), [plan, candidate]);
  const [adj, setAdj] = useState<StepAdjustment[]>(initial);
  const [touched, setTouched] = useState(false);
  const [loading, setLoading] = useState(false);
  const [keeping, setKeeping] = useState(false);
  const [result, setResult] = useState<PreviewResult | null>(null);
  const abort = useRef<AbortController | null>(null);

  useEffect(() => {
    if (!touched) return;
    const id = setTimeout(() => {
      abort.current?.abort();
      const ctl = new AbortController();
      abort.current = ctl;
      setLoading(true);
      api.preview(sessionId, { candidate: candidateIndex, steps: adj }, ctl.signal)
        .then((r) => { setResult(r); onPreview(r); })
        .catch((e) => { if ((e as Error).name !== "AbortError") toast((e as Error).message, "error"); })
        .finally(() => { if (abort.current === ctl) setLoading(false); });
    }, 450);
    return () => clearTimeout(id);
  }, [adj, touched]);   // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => () => abort.current?.abort(), []);

  const update = (i: number, patch: Partial<StepAdjustment>) => {
    setTouched(true);
    setAdj((a) => a.map((s) => (s.index === i ? { ...s, ...patch } : s)));
  };
  const reset = () => {
    abort.current?.abort();
    setAdj(initial);
    setTouched(false);
    setResult(null);
    onPreview(null);
  };
  const keep = async () => {
    setKeeping(true);
    try {
      const final = await api.preview(sessionId, { candidate: candidateIndex, steps: adj, final: true });   // full resolution
      if (!final.critic.passes) {
        toast(`This combination can't be kept: ${final.critic.reasons.join(" ")}`, "error");
        setResult(final);
        return;
      }
      onKeep(final.image_id);
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setKeeping(false);
    }
  };

  return (
    <details open className="rounded-2xl border border-sun/25 bg-sun/[.04] p-3 text-sm">
      <summary className="flex cursor-pointer items-center gap-2 font-medium"><SlidersHorizontal size={16} className="text-sun" /> Fine-tune before you keep it</summary>
      <p className="mt-1 text-xs text-haze">Switch steps off or change how strong they are. The preview updates as you go; nothing is saved until you keep it.</p>
      <div className="mt-3 space-y-3">
        {plan.steps.map((s, i) => {
          const a = adj[i];
          const controls = caps?.controls?.[s.skill] ?? [];
          return (
            <div key={`${s.task}-${i}`} className={cx("rounded-xl bg-dusk-950/40 p-3", !a.enabled && "opacity-60")}>
              <div className="flex items-center justify-between gap-2">
                <label className="flex items-center gap-2">
                  <input type="checkbox" checked={a.enabled} onChange={(e) => update(i, { enabled: e.target.checked })} className="size-4 accent-sun" />
                  <span className="font-medium">{s.label}</span>
                  {s.tier === "cloud" ? <Cloud size={12} className="text-rose" aria-label="Cloud step (adjusted without re-running)" /> : <Cpu size={12} className="text-mint" aria-label="On-device step" />}
                </label>
              </div>
              <div className="mt-2 space-y-2">
                <Slider label="Strength" value={a.strength} min={0.05} max={1} disabled={!a.enabled} onChange={(v) => update(i, { strength: v })} />
                {controls.map((c) => (
                  <Slider key={c.id} label={c.label} value={a.controls[c.id] ?? 1} min={0} max={2} disabled={!a.enabled}
                    onChange={(v) => update(i, { controls: { ...a.controls, [c.id]: v } })} />
                ))}
              </div>
            </div>
          );
        })}
      </div>
      <div className="mt-3 min-h-5 text-xs">
        {loading ? <span className="flex items-center gap-1.5 text-haze"><Loader2 size={13} className="animate-spin" /> Updating preview…</span>
          : result ? (
            <span className={result.critic.passes ? "text-haze" : "text-rose"}>
              Quality {result.critic.quality} · identity {result.critic.identity == null ? "n/a" : `${Math.round(result.critic.identity * 100)}%`}
              {!result.critic.passes && ` · ${result.critic.reasons.join(" ")}`}
              {result.notes.map((n) => <span key={n} className="block">{n}</span>)}
            </span>
          ) : touched ? null : <span className="text-haze">Showing the version as rendered.</span>}
      </div>
      <div className="mt-3 flex gap-2">
        <Button variant="quiet" onClick={reset} disabled={!touched || keeping}><RotateCcw size={14} /> Reset</Button>
        <Button variant="sun" className="flex-1" onClick={keep} loading={keeping} disabled={!touched || loading || busy}>
          {keeping ? "Rendering full size…" : "Keep this version"}
        </Button>
      </div>
    </details>
  );
}
