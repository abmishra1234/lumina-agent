import { LockKeyhole } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { useApp } from "../lib/app-context";
import { vault } from "../lib/vault";
import { Button, inputCls } from "./ui";

/** Personal data screens open only after the on-device vault is unlocked. */
export function VaultGate({ children, reason }: { children: ReactNode; reason: string }) {
  const { unlocked, setUnlocked } = useApp();
  const [exists, setExists] = useState<boolean | null>(null);
  const [pin, setPin] = useState("");
  const [pin2, setPin2] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    vault.exists().then(setExists);
  }, []);
  if (unlocked) return <>{children}</>;

  const submit = async () => {
    setErr("");
    if (pin.length < 6) return setErr("Use at least 6 digits or characters.");
    if (!exists && pin !== pin2) return setErr("The two PINs don't match.");
    setBusy(true);
    try {
      exists ? await vault.unlock(pin) : await vault.create(pin);
      setUnlocked(true);
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-md py-16">
      <div className="pane p-8">
        <span className="mb-5 grid size-12 place-items-center rounded-2xl bg-sun/15 text-sun">
          <LockKeyhole />
        </span>
        <h2 className="display text-3xl">{exists ? "Unlock your vault" : "Create your private vault"}</h2>
        <p className="mt-2 text-haze">{reason}</p>
        <p className="mt-2 text-sm text-haze">
          Everything in the vault is encrypted on this device with a key made from your PIN. We can't see it or recover it.
        </p>
        <form
          className="mt-6 space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            submit();
          }}
        >
          <input className={inputCls} type="password" inputMode="numeric" autoComplete="current-password" placeholder="PIN" value={pin} onChange={(e) => setPin(e.target.value)} aria-label="PIN" />
          {exists === false && (
            <input className={inputCls} type="password" inputMode="numeric" autoComplete="new-password" placeholder="Repeat PIN" value={pin2} onChange={(e) => setPin2(e.target.value)} aria-label="Repeat PIN" />
          )}
          {err && <p className="text-sm text-alarm" role="alert">{err}</p>}
          <Button variant="sun" className="w-full" loading={busy} type="submit">
            {exists ? "Unlock" : "Create vault"}
          </Button>
        </form>
      </div>
    </div>
  );
}
