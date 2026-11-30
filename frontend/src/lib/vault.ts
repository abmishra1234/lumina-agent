/**
 * Privacy Vault (FR-PRV-01..04) — on-device, encrypted at rest.
 *
 * - Key: PBKDF2-SHA256 (310k iterations) from the user's PIN → AES-256-GCM.
 *   The key exists only in memory while unlocked; nothing about it is stored.
 * - Storage: IndexedDB, every record individually encrypted with a fresh IV.
 * - Consent log: every data flow off the device is recorded locally and revocable.
 * Native apps map this to Secure Enclave / StrongBox; the contract is the same.
 */
const DB = "lumina-vault";
const STORE = "items";
const ITER = 310_000;
const enc = new TextEncoder();
const dec = new TextDecoder();

let key: CryptoKey | null = null;

function idb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const r = indexedDB.open(DB, 1);
    r.onupgradeneeded = () => r.result.createObjectStore(STORE);
    r.onsuccess = () => resolve(r.result);
    r.onerror = () => reject(r.error);
  });
}

async function raw<T>(mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest): Promise<T> {
  const db = await idb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE, mode);
    const req = fn(tx.objectStore(STORE));
    req.onsuccess = () => resolve(req.result as T);
    req.onerror = () => reject(req.error);
  });
}

export const b64 = {
  enc: (buf: ArrayBuffer | Uint8Array) => {
    const bytes = buf instanceof Uint8Array ? buf : new Uint8Array(buf);
    let s = "";
    for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    return btoa(s);
  },
  dec: (s: string) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0)),
};

async function derive(pin: string, salt: Uint8Array) {
  const base = await crypto.subtle.importKey("raw", enc.encode(pin), "PBKDF2", false, ["deriveKey"]);
  return crypto.subtle.deriveKey({ name: "PBKDF2", salt: salt as BufferSource, iterations: ITER, hash: "SHA-256" }, base,
    { name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]);
}

async function seal(k: CryptoKey, data: Uint8Array) {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const ct = await crypto.subtle.encrypt({ name: "AES-GCM", iv }, k, data as BufferSource);
  return { iv: b64.enc(iv), ct: b64.enc(ct) };
}

async function open(k: CryptoKey, rec: { iv: string; ct: string }) {
  return new Uint8Array(await crypto.subtle.decrypt({ name: "AES-GCM", iv: b64.dec(rec.iv) as BufferSource }, k, b64.dec(rec.ct) as BufferSource));
}

export interface ConsentRecord {
  id: string;
  purpose: string;
  items: string[];
  destination: string;
  timestamp: number;
  expires?: number;
  revoked?: boolean;
}

export const vault = {
  async exists() {
    return Boolean(await raw<unknown>("readonly", (s) => s.get("__meta")));
  },
  isUnlocked: () => key !== null,
  async create(pin: string) {
    const salt = crypto.getRandomValues(new Uint8Array(16));
    key = await derive(pin, salt);
    const check = await seal(key, enc.encode("lumina-ok"));
    await raw("readwrite", (s) => s.put({ salt: b64.enc(salt), check }, "__meta"));
  },
  async unlock(pin: string) {
    const meta = await raw<{ salt: string; check: { iv: string; ct: string } }>("readonly", (s) => s.get("__meta"));
    if (!meta) throw new Error("No vault yet");
    const k = await derive(pin, b64.dec(meta.salt));
    try {
      if (dec.decode(await open(k, meta.check)) !== "lumina-ok") throw new Error();
    } catch {
      throw new Error("That PIN didn't unlock your vault.");
    }
    key = k;
  },
  lock() {
    key = null;
  },
  async put<T>(name: string, value: T) {
    if (!key) throw new Error("Vault locked");
    const rec = await seal(key, enc.encode(JSON.stringify(value)));
    await raw("readwrite", (s) => s.put(rec, name));
  },
  async get<T>(name: string, fallback: T): Promise<T> {
    if (!key) return fallback;
    const rec = await raw<{ iv: string; ct: string } | undefined>("readonly", (s) => s.get(name));
    if (!rec) return fallback;
    return JSON.parse(dec.decode(await open(key, rec))) as T;
  },
  async putBlob(name: string, blob: Blob) {
    if (!key) throw new Error("Vault locked");
    const rec = await seal(key, new Uint8Array(await blob.arrayBuffer()));
    await raw("readwrite", (s) => s.put({ ...rec, type: blob.type }, name));
  },
  async getBlob(name: string): Promise<Blob | null> {
    if (!key) return null;
    const rec = await raw<{ iv: string; ct: string; type: string } | undefined>("readonly", (s) => s.get(name));
    return rec ? new Blob([(await open(key, rec)) as BlobPart], { type: rec.type }) : null;
  },
  async keys(): Promise<string[]> {
    const all = await raw<IDBValidKey[]>("readonly", (s) => s.getAllKeys());
    return all.map(String).filter((k) => !k.startsWith("__"));
  },
  async remove(name: string) {
    await raw("readwrite", (s) => s.delete(name));
  },
  async wipe() {
    key = null;
    await new Promise<void>((res) => {
      const r = indexedDB.deleteDatabase(DB);
      r.onsuccess = r.onerror = r.onblocked = () => res();
    });
  },
  async logConsent(c: Omit<ConsentRecord, "id" | "timestamp">) {
    if (!key) return;
    const log = await vault.get<ConsentRecord[]>("consents", []);
    log.unshift({ ...c, id: crypto.randomUUID(), timestamp: Date.now() });
    await vault.put("consents", log.slice(0, 500));
  },
};

/** E2E share: key goes in the URL fragment only (never sent to any server). */
export async function encryptForShare(data: Uint8Array) {
  const k = await crypto.subtle.generateKey({ name: "AES-GCM", length: 256 }, true, ["encrypt", "decrypt"]);
  const sealed = await seal(k, data);
  const rawKey = new Uint8Array(await crypto.subtle.exportKey("raw", k));
  return { ...sealed, key: b64.enc(rawKey).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "") };
}

export async function decryptShare(ct: string, iv: string, keyStr: string) {
  const norm = keyStr.replace(/-/g, "+").replace(/_/g, "/");
  const padded = norm + "=".repeat((4 - (norm.length % 4)) % 4);
  const k = await crypto.subtle.importKey("raw", b64.dec(padded) as BufferSource, "AES-GCM", false, ["decrypt"]);
  return open(k, { iv, ct });
}

/** Burn a visible view-only watermark into an image before sharing. */
export async function watermark(blob: Blob, text: string): Promise<Blob> {
  const bmp = await createImageBitmap(blob);
  const c = document.createElement("canvas");
  c.width = bmp.width;
  c.height = bmp.height;
  const g = c.getContext("2d")!;
  g.drawImage(bmp, 0, 0);
  const size = Math.max(16, Math.round(bmp.width / 28));
  g.font = `600 ${size}px "Instrument Sans", system-ui`;
  g.fillStyle = "rgba(255,255,255,0.28)";
  g.rotate(-Math.PI / 9);
  for (let y = -bmp.height; y < bmp.height * 2; y += size * 5)
    for (let x = -bmp.width; x < bmp.width * 2; x += g.measureText(text).width + size * 3) g.fillText(text, x, y);
  return new Promise((res) => c.toBlob((b) => res(b!), "image/jpeg", 0.9));
}
