"""Ephemeral, encrypted-at-rest image store.

Privacy contract (RFP FR-PRV-05, 6.3):
* image bytes are only held for the life of an active session and purged
  `ephemeral_ttl_minutes` after the last activity;
* bytes are AES-GCM encrypted on disk with a key derived (HKDF) from SECRET_KEY,
  so every worker/replica can read a session but the disk alone is useless;
* LangGraph checkpoints only ever hold image *ids*, never pixels;
* nothing here is logged or used for training.
"""
from __future__ import annotations

import io
import json
import os
import shutil
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from PIL import Image, ImageOps

from app.config import get_settings


def _derive_key() -> bytes:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    secret = get_settings().secret_key.encode()
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=b"lumina-ephemeral-store-v1", info=b"image-at-rest").derive(secret)


_AES = AESGCM(_derive_key())


@dataclass
class StoredImage:
    id: str
    session_id: str
    width: int
    height: int
    created: float


class EphemeralStore:
    def __init__(self, root: Path, ttl_minutes: int) -> None:
        self.root = root / "ephemeral"
        self.root.mkdir(parents=True, exist_ok=True)
        self.ttl = ttl_minutes * 60
        self._lock = threading.Lock()

    # ---- session bookkeeping -------------------------------------------------
    def _sdir(self, session_id: str) -> Path:
        d = self.root / session_id
        d.mkdir(parents=True, exist_ok=True)
        return d

    def touch(self, session_id: str) -> None:
        (self._sdir(session_id) / ".active").write_text(str(time.time()))

    def new_session(self) -> str:
        sid = uuid.uuid4().hex
        self.touch(sid)
        return sid

    def session_exists(self, session_id: str) -> bool:
        return (self.root / session_id).exists()

    # ---- images -------------------------------------------------------------
    def put(self, session_id: str, img: Image.Image, meta: dict | None = None) -> StoredImage:
        img = img.convert("RGB")
        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=False)
        image_id = uuid.uuid4().hex[:16]
        nonce = os.urandom(12)
        blob = nonce + _AES.encrypt(nonce, buf.getvalue(), session_id.encode())
        d = self._sdir(session_id)
        (d / f"{image_id}.bin").write_bytes(blob)
        info = {"w": img.width, "h": img.height, "t": time.time(), **(meta or {})}
        (d / f"{image_id}.json").write_text(json.dumps(info))
        self.touch(session_id)
        return StoredImage(image_id, session_id, img.width, img.height, info["t"])

    def get(self, session_id: str, image_id: str) -> Image.Image:
        path = self.root / session_id / f"{image_id}.bin"
        if not path.exists():
            raise FileNotFoundError(image_id)
        blob = path.read_bytes()
        raw = _AES.decrypt(blob[:12], blob[12:], session_id.encode())
        self.touch(session_id)
        return Image.open(io.BytesIO(raw)).convert("RGB")

    def get_np(self, session_id: str, image_id: str) -> np.ndarray:
        return np.asarray(self.get(session_id, image_id))

    def meta(self, session_id: str, image_id: str) -> dict:
        p = self.root / session_id / f"{image_id}.json"
        return json.loads(p.read_text()) if p.exists() else {}

    def put_json(self, session_id: str, name: str, data: dict) -> None:
        nonce = os.urandom(12)
        raw = json.dumps(data).encode()
        (self._sdir(session_id) / f"{name}.jsonc").write_bytes(nonce + _AES.encrypt(nonce, raw, session_id.encode()))

    def get_json(self, session_id: str, name: str) -> dict | None:
        p = self.root / session_id / f"{name}.jsonc"
        if not p.exists():
            return None
        blob = p.read_bytes()
        self.touch(session_id)
        return json.loads(_AES.decrypt(blob[:12], blob[12:], session_id.encode()))

    def delete_session(self, session_id: str) -> None:
        shutil.rmtree(self.root / session_id, ignore_errors=True)

    def purge_expired(self) -> int:
        now, removed = time.time(), 0
        with self._lock:
            for d in self.root.iterdir():
                marker = d / ".active"
                try:
                    last = float(marker.read_text()) if marker.exists() else 0
                except ValueError:
                    last = 0
                if now - last > self.ttl:
                    shutil.rmtree(d, ignore_errors=True)
                    removed += 1
        return removed


def load_upload(data: bytes, keep_exif: bool = False) -> tuple[Image.Image, dict]:
    """Decode an upload, honour EXIF orientation, strip metadata by default (FR-ING-02)."""
    s = get_settings()
    try:
        from pillow_heif import register_heif_opener  # optional HEIC/HEIF support

        register_heif_opener()
    except Exception:  # pragma: no cover - optional
        pass
    Image.MAX_IMAGE_PIXELS = s.max_pixels
    img = Image.open(io.BytesIO(data))
    exif_present = bool(img.info.get("exif"))
    img = ImageOps.exif_transpose(img).convert("RGB")
    meta = {"exif_stripped": not keep_exif, "exif_present": exif_present, "orig_w": img.width, "orig_h": img.height}
    # The working copy is capped for interactive speed; export can upscale later.
    max_side = 2048
    if max(img.size) > max_side:
        img.thumbnail((max_side, max_side), Image.LANCZOS)
    return img, meta


def to_bytes(img: Image.Image, fmt: str = "JPEG", quality: int = 92, meta_text: dict | None = None) -> bytes:
    buf = io.BytesIO()
    fmt = fmt.upper()
    if fmt == "PNG":
        from PIL.PngImagePlugin import PngInfo

        info = PngInfo()
        for k, v in (meta_text or {}).items():
            info.add_text(k, str(v))
        img.save(buf, format="PNG", pnginfo=info)
    elif fmt == "WEBP":
        img.save(buf, format="WEBP", quality=quality)
    else:
        exif = Image.Exif()
        if meta_text:
            exif[0x010E] = json.dumps(meta_text)[:1800]  # ImageDescription carries the AI label
            exif[0x0131] = "Lumina Agent"                # Software
        img.save(buf, format="JPEG", quality=quality, exif=exif.tobytes())
    return buf.getvalue()


_store: EphemeralStore | None = None


def get_store() -> EphemeralStore:
    global _store
    if _store is None:
        s = get_settings()
        _store = EphemeralStore(s.data_dir, s.ephemeral_ttl_minutes)
    return _store
