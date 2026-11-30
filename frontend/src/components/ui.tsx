import { AnimatePresence, motion } from "motion/react";
import { X } from "lucide-react";
import { createContext, useCallback, useContext, useState, type ButtonHTMLAttributes, type ReactNode } from "react";

const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");
export { cx };

type BtnVariant = "sun" | "ghost" | "quiet" | "danger";
export function Button({ variant = "ghost", className, loading, children, ...p }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: BtnVariant; loading?: boolean }) {
  const styles: Record<BtnVariant, string> = {
    sun: "bg-sun text-dusk-900 hover:bg-sun-soft font-semibold shadow-[0_8px_30px_-8px_rgba(255,197,102,.6)]",
    ghost: "bg-dusk-700/60 text-paper hover:bg-dusk-600 border border-paper/10",
    quiet: "text-haze hover:text-paper hover:bg-paper/5",
    danger: "bg-alarm/15 text-alarm hover:bg-alarm/25 border border-alarm/30",
  };
  return (
    <button
      {...p}
      disabled={p.disabled || loading}
      className={cx("inline-flex items-center justify-center gap-2 rounded-[var(--radius-control)] px-4 py-2.5 text-sm transition-colors disabled:cursor-not-allowed disabled:opacity-50", styles[variant], className)}
    >
      {loading && <span className="size-4 animate-spin rounded-full border-2 border-current border-t-transparent" aria-hidden />}
      {children}
    </button>
  );
}

export function Toggle({ checked, onChange, label, hint }: { checked: boolean; onChange: (v: boolean) => void; label: string; hint?: string }) {
  return (
    <label className="flex cursor-pointer items-start gap-3">
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        onClick={() => onChange(!checked)}
        className={cx("relative mt-0.5 h-6 w-10 shrink-0 rounded-full transition-colors", checked ? "bg-sun" : "bg-dusk-600")}
      >
        <span className={cx("absolute left-0 top-0.5 size-5 rounded-full bg-paper transition-transform", checked ? "translate-x-[18px]" : "translate-x-0.5")} />
      </button>
      <span className="text-sm">
        <span className="block text-paper">{label}</span>
        {hint && <span className="block text-haze">{hint}</span>}
      </span>
    </label>
  );
}

export function Segmented<T extends string>({ value, options, onChange, label }: { value: T; options: { value: T; label: string }[]; onChange: (v: T) => void; label: string }) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex rounded-full bg-dusk-950/60 p-1">
      {options.map((o) => (
        <button
          key={o.value}
          role="radio"
          aria-checked={value === o.value}
          onClick={() => onChange(o.value)}
          className={cx("rounded-full px-3 py-1 text-xs transition-colors", value === o.value ? "bg-paper text-dusk-900 font-semibold" : "text-haze hover:text-paper")}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Meter({ value, max = 100, tone = "sun" }: { value: number; max?: number; tone?: "sun" | "rose" | "mint" }) {
  const color = { sun: "bg-sun", rose: "bg-rose", mint: "bg-mint" }[tone];
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-dusk-950/70" role="meter" aria-valuenow={value} aria-valuemax={max}>
      <div className={cx("h-full rounded-full", color)} style={{ width: `${Math.min(100, (value / max) * 100)}%` }} />
    </div>
  );
}

export function Modal({ open, onClose, title, children, wide }: { open: boolean; onClose: () => void; title: string; children: ReactNode; wide?: boolean }) {
  return (
    <AnimatePresence>
      {open && (
        <motion.div className="fixed inset-0 z-50 grid place-items-center bg-dusk-950/70 p-4 backdrop-blur-sm" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose}>
          <motion.div
            role="dialog"
            aria-modal
            aria-label={title}
            onClick={(e) => e.stopPropagation()}
            initial={{ y: 24, opacity: 0 }}
            animate={{ y: 0, opacity: 1 }}
            exit={{ y: 12, opacity: 0 }}
            className={cx("pane max-h-[90dvh] w-full overflow-y-auto p-6", wide ? "max-w-4xl" : "max-w-lg")}
          >
            <div className="mb-4 flex items-start justify-between gap-4">
              <h2 className="display text-2xl">{title}</h2>
              <button onClick={onClose} aria-label="Close" className="rounded-full p-1 text-haze hover:text-paper">
                <X size={20} />
              </button>
            </div>
            {children}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

/* ---------- toasts ---------- */
type Toast = { id: number; text: string; tone: "ok" | "error" };
const ToastCtx = createContext<(text: string, tone?: Toast["tone"]) => void>(() => {});
export const useToast = () => useContext(ToastCtx);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const push = useCallback((text: string, tone: Toast["tone"] = "ok") => {
    const id = Date.now() + Math.random();
    setItems((s) => [...s, { id, text, tone }]);
    setTimeout(() => setItems((s) => s.filter((t) => t.id !== id)), 5000);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="pointer-events-none fixed inset-x-0 bottom-4 z-[60] flex flex-col items-center gap-2 px-4" aria-live="polite">
        <AnimatePresence>
          {items.map((t) => (
            <motion.div
              key={t.id}
              initial={{ y: 16, opacity: 0 }}
              animate={{ y: 0, opacity: 1 }}
              exit={{ opacity: 0 }}
              className={cx("pointer-events-auto max-w-md rounded-2xl px-4 py-3 text-sm shadow-xl", t.tone === "error" ? "bg-alarm text-dusk-900" : "bg-paper text-dusk-900")}
            >
              {t.text}
            </motion.div>
          ))}
        </AnimatePresence>
      </div>
    </ToastCtx.Provider>
  );
}

export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <label className="block text-sm">
      <span className="mb-1.5 block text-haze">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-haze/80">{hint}</span>}
    </label>
  );
}

export const inputCls =
  "w-full rounded-[var(--radius-control)] border border-paper/10 bg-dusk-950/60 px-3 py-2.5 text-paper placeholder:text-haze/60 focus:border-sun/60 focus:outline-none";
