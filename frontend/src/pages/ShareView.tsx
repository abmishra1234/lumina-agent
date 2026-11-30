import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { decryptShare } from "../lib/vault";

/** Recipient view: decrypts in the browser with the key from the URL fragment. */
export default function ShareView({ id }: { id: string }) {
  const [src, setSrc] = useState<string | null>(null);
  const [meta, setMeta] = useState<{ recipient_label: string; expires: number } | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    const key = new URLSearchParams(location.hash.slice(1)).get("k");
    if (!key) return setErr("This link is missing its key. Ask the sender for the full link.");
    api.shareGet(id)
      .then(async (r) => {
        const bytes = await decryptShare(r.ciphertext, r.iv, key);
        setSrc(URL.createObjectURL(new Blob([bytes as BlobPart], { type: "image/jpeg" })));
        setMeta(r);
      })
      .catch((e) => setErr(e.message || "This link was revoked or has expired."));
  }, [id]);
  return (
    <main className="mx-auto grid min-h-dvh max-w-4xl place-items-center p-6">
      {err ? <p className="pane p-8 text-center text-haze">{err}</p> : src ? (
        <figure className="space-y-3" onContextMenu={(e) => e.preventDefault()}>
          <img src={src} alt="Shared privately with you" className="max-h-[80dvh] rounded-[var(--radius-pane)]" draggable={false} />
          <figcaption className="text-center text-sm text-haze">
            Shared privately{meta?.recipient_label ? ` with ${meta.recipient_label}` : ""}. View only, expires {meta && new Date(meta.expires * 1000).toLocaleString()}.
          </figcaption>
        </figure>
      ) : <p className="text-haze">Decrypting on your device…</p>}
    </main>
  );
}
