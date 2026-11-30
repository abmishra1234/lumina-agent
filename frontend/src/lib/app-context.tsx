import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api } from "./api";
import type { Capabilities } from "./types";
import { vault } from "./vault";

interface Ctx {
  caps: Capabilities | null;
  unlocked: boolean;
  setUnlocked: (v: boolean) => void;
  cloudDefault: boolean;
  setCloudDefault: (v: boolean) => void;
}
const AppCtx = createContext<Ctx>(null as never);
export const useApp = () => useContext(AppCtx);

export function AppProvider({ children }: { children: ReactNode }) {
  const [caps, setCaps] = useState<Capabilities | null>(null);
  const [unlocked, setUnlocked] = useState(vault.isUnlocked());
  const [cloudDefault, setCloudDefault] = useState(false); // privacy-first: off until the user opts in
  useEffect(() => {
    api.capabilities().then(setCaps).catch(() => setCaps(null));
  }, []);
  return <AppCtx.Provider value={{ caps, unlocked, setUnlocked, cloudDefault, setCloudDefault }}>{children}</AppCtx.Provider>;
}

/** Tiny pathname router (keeps the bundle lean; share links need real paths). */
export function useRoute(): [string, (p: string) => void] {
  const [path, setPath] = useState(location.pathname);
  useEffect(() => {
    const on = () => setPath(location.pathname);
    addEventListener("popstate", on);
    return () => removeEventListener("popstate", on);
  }, []);
  return [path, (p: string) => {
    history.pushState({}, "", p);
    setPath(p);
    scrollTo({ top: 0 });
  }];
}
