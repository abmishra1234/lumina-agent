import { ImagePlus } from "lucide-react";
import { useRef, useState, type ReactNode } from "react";
import { cx } from "./ui";

export function Dropzone({ onFile, children, compact }: { onFile: (f: File) => void; children?: ReactNode; compact?: boolean }) {
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        const f = e.dataTransfer.files[0];
        if (f) onFile(f);
      }}
      className={cx(
        "group relative grid place-items-center rounded-[var(--radius-pane)] border-2 border-dashed text-center transition-colors",
        compact ? "min-h-40 p-6" : "min-h-[52dvh] p-10",
        over ? "border-sun bg-sun/5" : "border-paper/15 hover:border-sun/50",
      )}
    >
      <div className="flex flex-col items-center gap-4">
        <span className="grid size-14 place-items-center rounded-2xl bg-sun/15 text-sun">
          <ImagePlus size={26} />
        </span>
        {children}
        <button onClick={() => input.current?.click()} className="rounded-full bg-paper px-5 py-2.5 text-sm font-semibold text-dusk-900 hover:bg-sun-soft">
          Choose a photo
        </button>
        <span className="text-xs text-haze">JPEG, PNG, HEIC, WEBP up to 40 MB, or drop it here</span>
      </div>
      <input
        ref={input}
        type="file"
        accept="image/jpeg,image/png,image/webp,image/heic,image/heif"
        capture="environment"
        className="sr-only"
        onChange={(e) => e.target.files?.[0] && onFile(e.target.files[0])}
      />
    </div>
  );
}
