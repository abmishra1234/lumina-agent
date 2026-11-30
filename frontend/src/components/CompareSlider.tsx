import { useCallback, useRef, useState } from "react";

/** Before/after compare with a draggable beam of light — the signature Lumina interaction. */
export function CompareSlider({ before, after, beforeLabel = "Before", afterLabel = "After", className = "" }: {
  before: string;
  after: string;
  beforeLabel?: string;
  afterLabel?: string;
  className?: string;
}) {
  const [pos, setPos] = useState(50);
  const ref = useRef<HTMLDivElement>(null);
  const move = useCallback((clientX: number) => {
    const r = ref.current?.getBoundingClientRect();
    if (r) setPos(Math.min(100, Math.max(0, ((clientX - r.left) / r.width) * 100)));
  }, []);

  return (
    <div
      ref={ref}
      className={`relative select-none overflow-hidden rounded-[var(--radius-pane)] bg-dusk-950 touch-none ${className}`}
      onPointerDown={(e) => {
        (e.target as HTMLElement).setPointerCapture(e.pointerId);
        move(e.clientX);
      }}
      onPointerMove={(e) => e.buttons && move(e.clientX)}
    >
      <img src={after} alt={afterLabel} className="block h-full max-h-[68dvh] w-full object-contain" draggable={false} />
      <img
        src={before}
        alt={beforeLabel}
        className="absolute inset-0 block h-full w-full object-contain"
        style={{ clipPath: `inset(0 ${100 - pos}% 0 0)` }}
        draggable={false}
      />
      <div className="beam pointer-events-none absolute inset-y-0 w-[3px] -translate-x-1/2" style={{ left: `${pos}%` }} />
      <input
        type="range"
        min={0}
        max={100}
        value={pos}
        onChange={(e) => setPos(Number(e.target.value))}
        aria-label="Compare before and after"
        className="absolute inset-x-0 bottom-0 h-8 w-full cursor-ew-resize opacity-0"
      />
      <span className="pointer-events-none absolute left-3 top-3 rounded-full bg-dusk-950/70 px-3 py-1 text-xs text-haze">{beforeLabel}</span>
      <span className="pointer-events-none absolute right-3 top-3 rounded-full bg-sun/90 px-3 py-1 text-xs font-semibold text-dusk-900">{afterLabel}</span>
    </div>
  );
}
