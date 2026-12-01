import { ImagePlus, Loader2, Sparkles, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import type { BackgroundTemplate } from "../lib/types";
import { cx, useToast } from "./ui";

/** Pick a destination background (built-in or your own upload) for Dream Scene. */
export function ScenePicker({ value, onChange }: { value: string; onChange: (key: string) => void }) {
  const toast = useToast();
  const [templates, setTemplates] = useState<BackgroundTemplate[]>([]);
  const [canCreate, setCanCreate] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);

  const load = () =>
    api.backgrounds().then((r) => {
      setTemplates(r.templates);
      setCanCreate(r.can_create);
    }).catch(() => {});
  useEffect(() => { load(); }, []);

  const pick = async (t: BackgroundTemplate) => {
    if (t.ready) return onChange(t.key);
    if (!canCreate) return toast("Creating destination backgrounds needs cloud AI on the server. Upload your own background instead.", "error");
    setBusy(t.key);
    try {
      await api.createBackground(t.key);   // created once, then cached for everyone
      await load();
      onChange(t.key);
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setBusy(null);
    }
  };

  const upload = async (f: File) => {
    setBusy("upload");
    try {
      const t = await api.uploadBackground(f, f.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ").slice(0, 60));
      await load();
      onChange(t.key);
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setBusy(null);
    }
  };

  const remove = async (t: BackgroundTemplate) => {
    await api.deleteBackground(t.key).catch(() => {});
    if (value === t.key) onChange("");
    load();
  };

  return (
    <div>
      <div className="grid grid-cols-3 gap-2 sm:grid-cols-4">
        <button type="button" onClick={() => input.current?.click()} disabled={busy !== null}
          className="flex aspect-[4/5] flex-col items-center justify-center gap-1 rounded-xl border border-dashed border-paper/25 p-2 text-center text-[11px] text-haze hover:border-sun/60 hover:text-paper">
          {busy === "upload" ? <Loader2 size={18} className="animate-spin" /> : <ImagePlus size={18} />}
          Add your own
        </button>
        {templates.map((t) => {
          const on = value === t.key;
          return (
            <div key={t.key} className="relative">
              <button type="button" onClick={() => pick(t)} aria-pressed={on} disabled={busy !== null} title={`${t.name}${t.place ? `, ${t.place}` : ""}`}
                className={cx("relative block aspect-[4/5] w-full overflow-hidden rounded-xl text-left ring-2 transition", on ? "ring-sun" : "ring-transparent hover:ring-paper/30")}
                style={!t.ready && t.palette ? { background: `linear-gradient(180deg, rgb(${t.palette[0]}), rgb(${t.palette[1]}))` } : undefined}>
                {t.ready && <img src={api.backgroundUrl(t.key, 320)} alt="" loading="lazy" className="absolute inset-0 size-full object-cover" />}
                {!t.ready && (
                  <span className="absolute inset-0 grid place-items-center bg-dusk-950/30 text-[10px] text-paper">
                    {busy === t.key ? <Loader2 size={18} className="animate-spin" /> : <span className="flex items-center gap-1 rounded-full bg-dusk-950/60 px-2 py-0.5"><Sparkles size={11} />{canCreate ? "Create" : "Needs AI"}</span>}
                  </span>
                )}
                <span className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-dusk-950/90 to-transparent px-1.5 pb-1 pt-4 text-[11px] leading-tight text-paper">
                  {t.name}
                  {t.place && <span className="block text-[10px] text-paper/70">{t.place}</span>}
                </span>
              </button>
              {t.source === "custom" && (
                <button type="button" onClick={() => remove(t)} aria-label={`Delete ${t.name}`}
                  className="absolute right-1 top-1 rounded-full bg-dusk-950/70 p-0.5 text-paper/80 hover:text-paper"><X size={12} /></button>
              )}
            </div>
          );
        })}
      </div>
      <input ref={input} type="file" accept="image/jpeg,image/png,image/webp,image/heic,image/heif" className="sr-only" tabIndex={-1}
        onChange={(e) => { const f = e.target.files?.[0]; if (f) upload(f); e.target.value = ""; }} />
      <p className="mt-2 text-xs text-haze">
        Destinations are created once with AI from a text description (your photo isn't sent), then reused. Your own backgrounds are stored without location data.
      </p>
    </div>
  );
}
