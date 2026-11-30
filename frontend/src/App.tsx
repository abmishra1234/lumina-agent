import { Aperture, Dumbbell, LockKeyhole, Sparkles, UserRound } from "lucide-react";
import { lazy, Suspense } from "react";
import { cx } from "./components/ui";
import { useApp, useRoute } from "./lib/app-context";
import Studio from "./pages/Studio";

const Advance = lazy(() => import("./pages/Advance"));
const Coach = lazy(() => import("./pages/Coach"));
const Vault = lazy(() => import("./pages/Vault"));
const ShareView = lazy(() => import("./pages/ShareView"));

const NAV = [
  { path: "/", label: "Studio", icon: Aperture },
  { path: "/advance", label: "Advance", icon: UserRound },
  { path: "/coach", label: "Coach", icon: Dumbbell },
  { path: "/vault", label: "Vault", icon: LockKeyhole },
];

export default function App() {
  const [path, go] = useRoute();
  const { caps, unlocked } = useApp();

  if (path.startsWith("/s/"))
    return <Suspense fallback={null}><ShareView id={path.slice(3)} /></Suspense>;

  return (
    <div className="mx-auto flex min-h-dvh max-w-[1440px] flex-col px-4 pb-24 md:px-8 md:pb-10">
      <a href="#main" className="sr-only focus:not-sr-only">Skip to content</a>
      <header className="flex items-center justify-between gap-6 py-5">
        <button onClick={() => go("/")} className="flex items-center gap-3" aria-label="Lumina home">
          <span className="relative grid size-9 place-items-center rounded-xl bg-dusk-800">
            <span className="size-4 rounded-full bg-gradient-to-br from-sun-soft via-sun to-rose shadow-[0_0_18px_rgba(255,197,102,.7)]" />
          </span>
          <span className="display text-2xl">Lumina</span>
        </button>
        <nav aria-label="Main" className="hidden gap-1 rounded-full bg-dusk-800/70 p-1 md:flex">
          {NAV.map((n) => (
            <button key={n.path} onClick={() => go(n.path)} aria-current={path === n.path ? "page" : undefined}
              className={cx("flex items-center gap-2 rounded-full px-4 py-2 text-sm transition-colors", path === n.path ? "bg-paper text-dusk-900 font-semibold" : "text-haze hover:text-paper")}>
              <n.icon size={16} /> {n.label}
            </button>
          ))}
        </nav>
        <div className="flex items-center gap-3 text-xs text-haze">
          <span className={cx("flex items-center gap-1.5 rounded-full px-3 py-1.5", unlocked ? "bg-mint/10 text-mint" : "bg-dusk-800")}>
            <LockKeyhole size={13} /> {unlocked ? "Vault open" : "Vault locked"}
          </span>
          {caps && (caps.claude || caps.gemini) && <span className="hidden items-center gap-1.5 lg:flex"><Sparkles size={13} className="text-sun" /> Cloud AI available on request</span>}
        </div>
      </header>

      <main id="main" className="flex-1">
        <Suspense fallback={<p className="py-20 text-center text-haze">Loading…</p>}>
          {path === "/advance" ? <Advance go={go} /> : path === "/coach" ? <Coach /> : path === "/vault" ? <Vault /> : <Studio />}
        </Suspense>
      </main>

      <footer className="mt-12 flex flex-wrap justify-between gap-3 border-t border-paper/5 pt-6 text-xs text-haze">
        <span>Edits are labelled with AI provenance. Coach guidance isn't medical advice.</span>
        <span>Your photos are processed temporarily and never used for training.</span>
      </footer>

      <nav aria-label="Main mobile" className="fixed inset-x-3 bottom-3 z-40 flex justify-around rounded-2xl bg-dusk-800/95 p-2 backdrop-blur md:hidden">
        {NAV.map((n) => (
          <button key={n.path} onClick={() => go(n.path)} aria-current={path === n.path ? "page" : undefined}
            className={cx("flex flex-col items-center gap-0.5 rounded-xl px-3 py-1.5 text-[11px]", path === n.path ? "text-sun" : "text-haze")}>
            <n.icon size={20} /> {n.label}
          </button>
        ))}
      </nav>
    </div>
  );
}
