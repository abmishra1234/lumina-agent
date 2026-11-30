import { Copy, Link2, Lock, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { VaultGate } from "../components/VaultGate";
import { Button, Field, Modal, Toggle, inputCls, useToast } from "../components/ui";
import { api } from "../lib/api";
import { useApp } from "../lib/app-context";
import { encryptForShare, vault, watermark, type ConsentRecord } from "../lib/vault";

interface ShareRec { id: string; revoke_key: string; label: string; expires: number; url: string; item: string }

export default function Vault() {
  return (
    <VaultGate reason="Your photos, plans, consents and connected accounts live here, encrypted on this device.">
      <VaultInner />
    </VaultGate>
  );
}

function VaultInner() {
  const toast = useToast();
  const { setUnlocked } = useApp();
  const [keys, setKeys] = useState<string[]>([]);
  const [thumbs, setThumbs] = useState<Record<string, string>>({});
  const [consents, setConsents] = useState<ConsentRecord[]>([]);
  const [shares, setShares] = useState<ShareRec[]>([]);
  const [creds, setCreds] = useState<Record<string, any>>({});
  const [sharing, setSharing] = useState<string | null>(null);
  const [wipeOpen, setWipeOpen] = useState(false);

  const load = async () => {
    const k = await vault.keys();
    setKeys(k);
    const t: Record<string, string> = {};
    for (const key of k.filter((x) => x.startsWith("image:") || x.startsWith("checkin:"))) {
      const b = await vault.getBlob(key);
      if (b) t[key] = URL.createObjectURL(b);
    }
    setThumbs(t);
    setConsents(await vault.get("consents", []));
    setShares(await vault.get("shares", []));
    setCreds(await vault.get("social_creds", {}));
  };
  useEffect(() => {
    load();
  }, []);

  const revokeConsent = async (id: string) => {
    const next = consents.map((c) => (c.id === id ? { ...c, revoked: true } : c));
    await vault.put("consents", next);
    setConsents(next);
    toast("Consent revoked. Future actions will ask again.");
  };

  const revokeShare = async (s: ShareRec) => {
    await api.shareRevoke(s.id, s.revoke_key).catch(() => {});
    const next = shares.filter((x) => x.id !== s.id);
    await vault.put("shares", next);
    setShares(next);
    toast("Link revoked. It no longer opens.");
  };

  const disconnect = async (p: string) => {
    const next = { ...creds };
    delete next[p];
    await vault.put("social_creds", next);
    setCreds(next);
  };

  const images = keys.filter((k) => thumbs[k]);
  const other = keys.filter((k) => !thumbs[k] && !["consents", "shares", "social_creds"].includes(k));

  return (
    <section className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="display text-5xl">Privacy vault</h1>
          <p className="mt-2 max-w-[60ch] text-haze">Encrypted with AES-256 on this device. Nothing here leaves without your approval, and every approval is listed below.</p>
        </div>
        <div className="flex gap-2">
          <Button onClick={() => { vault.lock(); setUnlocked(false); }}><Lock size={16} /> Lock</Button>
          <Button variant="danger" onClick={() => setWipeOpen(true)}><Trash2 size={16} /> Erase everything</Button>
        </div>
      </div>

      <div className="pane p-5">
        <h2 className="font-semibold">Photos</h2>
        {images.length ? (
          <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6">
            {images.map((k) => (
              <figure key={k} className="overflow-hidden rounded-2xl bg-dusk-950">
                <img src={thumbs[k]} alt={k} className="aspect-square w-full object-cover" />
                <figcaption className="flex items-center justify-between p-2 text-xs">
                  <span className="truncate text-haze">{k.startsWith("checkin:") ? `Check-in ${k.slice(8)}` : new Date(Number(k.slice(6))).toLocaleDateString()}</span>
                  <span className="flex gap-1">
                    <button aria-label="Share with someone" onClick={() => setSharing(k)} className="rounded p-1 text-sun hover:bg-paper/5"><Link2 size={14} /></button>
                    <button aria-label="Delete" onClick={async () => { await vault.remove(k); load(); }} className="rounded p-1 text-haze hover:bg-paper/5"><Trash2 size={14} /></button>
                  </span>
                </figcaption>
              </figure>
            ))}
          </div>
        ) : <p className="mt-2 text-sm text-haze">Save a finished photo from the Studio to keep it here.</p>}
        {other.length > 0 && <p className="mt-4 text-sm text-haze">Also stored: {other.join(", ").replace(/_/g, " ")}</p>}
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <div className="pane p-5">
          <h2 className="font-semibold">Shared links</h2>
          {shares.length ? (
            <ul className="mt-3 space-y-2">
              {shares.map((s) => (
                <li key={s.id} className="flex items-center justify-between gap-3 rounded-xl bg-dusk-950/50 p-3 text-sm">
                  <span><span className="block">{s.label || "Someone"}</span><span className="text-xs text-haze">Expires {new Date(s.expires * 1000).toLocaleString()}</span></span>
                  <span className="flex gap-2">
                    <Button variant="quiet" className="!px-2 !py-1" onClick={() => { navigator.clipboard.writeText(s.url); toast("Link copied."); }}><Copy size={14} /></Button>
                    <Button variant="danger" className="!px-3 !py-1 text-xs" onClick={() => revokeShare(s)}>Revoke</Button>
                  </span>
                </li>
              ))}
            </ul>
          ) : <p className="mt-2 text-sm text-haze">Share a photo, report or plan with a trainer or friend. Links are end-to-end encrypted and expire.</p>}
        </div>
        <div className="pane p-5">
          <h2 className="font-semibold">Connected accounts</h2>
          {Object.keys(creds).length ? (
            <ul className="mt-3 space-y-2">
              {Object.entries(creds).map(([p, c]) => (
                <li key={p} className="flex items-center justify-between rounded-xl bg-dusk-950/50 p-3 text-sm">
                  <span className="capitalize">{p} <span className="text-haze">{c.page_name || c.name || ""}</span></span>
                  <Button variant="quiet" className="!py-1 text-xs" onClick={() => disconnect(p)}>Disconnect</Button>
                </li>
              ))}
            </ul>
          ) : <p className="mt-2 text-sm text-haze">Connect accounts when you publish. Tokens are kept only here.</p>}
        </div>
      </div>

      <div className="pane p-5">
        <h2 className="font-semibold">Consent history</h2>
        {consents.length ? (
          <ul className="mt-3 divide-y divide-paper/5">
            {consents.map((c) => (
              <li key={c.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
                <span>
                  <span className="block">{c.purpose}</span>
                  <span className="text-xs text-haze">{c.items.join(", ")} to {c.destination}, {new Date(c.timestamp).toLocaleString()}</span>
                </span>
                {c.revoked ? <span className="text-xs text-haze">Revoked</span> : <Button variant="quiet" className="!py-1 text-xs" onClick={() => revokeConsent(c.id)}>Revoke</Button>}
              </li>
            ))}
          </ul>
        ) : <p className="mt-2 text-sm text-haze">No data has left this device yet.</p>}
      </div>

      <ShareDialog itemKey={sharing} onClose={() => setSharing(null)} onDone={load} />
      <Modal open={wipeOpen} onClose={() => setWipeOpen(false)} title="Erase your vault?">
        <p className="text-haze">This permanently deletes every photo, plan, check-in, consent record and connected account on this device. It can't be undone.</p>
        <div className="mt-6 flex justify-end gap-3">
          <Button onClick={() => setWipeOpen(false)}>Keep my vault</Button>
          <Button variant="danger" onClick={async () => { await vault.wipe(); setUnlocked(false); }}>Erase everything</Button>
        </div>
      </Modal>
    </section>
  );
}

function ShareDialog({ itemKey, onClose, onDone }: { itemKey: string | null; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const [label, setLabel] = useState("");
  const [hours, setHours] = useState(24);
  const [once, setOnce] = useState(false);
  const [mark, setMark] = useState(true);
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);

  const create = async () => {
    if (!itemKey) return;
    setBusy(true);
    try {
      let blob = (await vault.getBlob(itemKey))!;
      if (mark) blob = await watermark(blob, `Shared with ${label || "you"}, view only`);
      const sealed = await encryptForShare(new Uint8Array(await blob.arrayBuffer()));
      const r = await api.shareCreate({ ciphertext: sealed.ct, iv: sealed.iv, kind: "image", recipient_label: label, expires_hours: hours, view_once: once });
      const link = `${location.origin}/s/${r.share_id}#k=${sealed.key}`;
      const list = await vault.get<ShareRec[]>("shares", []);
      await vault.put("shares", [{ id: r.share_id, revoke_key: r.revoke_key, label, expires: r.expires, url: link, item: itemKey }, ...list]);
      await vault.logConsent({ purpose: `Share with ${label || "a contact"}`, items: [itemKey], destination: "End-to-end encrypted link", expires: r.expires * 1000 });
      setUrl(link);
      onDone();
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal open={Boolean(itemKey)} onClose={() => { setUrl(""); onClose(); }} title="Share with someone you choose">
      {url ? (
        <div className="space-y-4">
          <p className="text-haze">Send this link privately. The key is inside the link, so our servers only ever hold scrambled data.</p>
          <input readOnly value={url} className={inputCls} onFocus={(e) => e.target.select()} />
          <Button variant="sun" className="w-full" onClick={() => { navigator.clipboard.writeText(url); toast("Link copied."); }}>Copy link</Button>
        </div>
      ) : (
        <div className="space-y-4">
          <Field label="Who is it for?"><input className={inputCls} placeholder="Trainer Rahul" value={label} onChange={(e) => setLabel(e.target.value)} /></Field>
          <Field label="Link expires after">
            <select className={inputCls} value={hours} onChange={(e) => setHours(Number(e.target.value))}>
              {[1, 24, 72, 168].map((h) => <option key={h} value={h}>{h < 24 ? `${h} hour` : `${h / 24} day${h > 24 ? "s" : ""}`}</option>)}
            </select>
          </Field>
          <Toggle checked={once} onChange={setOnce} label="Open once only" />
          <Toggle checked={mark} onChange={setMark} label="View-only watermark" hint="Adds the recipient's name across the image." />
          <Button variant="sun" className="w-full" onClick={create} loading={busy}>Create private link</Button>
        </div>
      )}
    </Modal>
  );
}
