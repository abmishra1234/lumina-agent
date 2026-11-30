import { cx } from "./ui";

const STEPS = ["Identify", "Select", "Plan & render", "Your feedback"];

/** The HITL loop is a real sequence, so numbered steps carry meaning here. */
export function LoopStepper({ active, iteration }: { active: number; iteration: number }) {
  return (
    <ol className="flex flex-wrap items-center gap-x-1 gap-y-2 text-xs" aria-label={`Refinement round ${iteration}`}>
      {STEPS.map((s, i) => (
        <li key={s} className="flex items-center gap-1">
          <span
            className={cx(
              "flex items-center gap-2 rounded-full px-3 py-1.5",
              i === active ? "bg-sun text-dusk-900 font-semibold" : i < active ? "bg-dusk-700 text-paper" : "text-haze",
            )}
            aria-current={i === active ? "step" : undefined}
          >
            <span className="tabular-nums">{i + 1}</span>
            {s}
          </span>
          {i < STEPS.length - 1 && <span className="h-px w-4 bg-paper/15" aria-hidden />}
        </li>
      ))}
      <li className="ml-2 text-haze">Round {iteration}. The loop runs until you choose Done.</li>
    </ol>
  );
}
