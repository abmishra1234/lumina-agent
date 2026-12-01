"""Background template library for Dream Scenes.

Two kinds of templates (background "plates"):

* Built-in destinations: a curated list of places. Each plate is created once with the
  configured image model from a text prompt only (no user photo or personal data is
  sent), then cached on disk and reused by everyone.
* Custom templates: backgrounds the user uploads (their own travel photos). Metadata is
  stripped on import.

Every plate carries light metadata (colour of the light, brightness, side the light comes
from, horizon height) that the compositor uses to blend a person in naturally.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
import uuid
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

from app.config import get_settings

log = logging.getLogger("lumina.scenes")
PLATE_MAX = 2560

# key: name, place, prompt (what the camera sees), light, palette (placeholder thumb), horizon (0 top .. 1 bottom)
DESTINATIONS: dict[str, dict] = {
    "taj_mahal_sunrise": {"name": "Taj Mahal at sunrise", "place": "Agra, India", "light": "soft warm sunrise light",
                          "prompt": "the Taj Mahal seen across its long reflecting pool and gardens at sunrise, soft pink-gold sky",
                          "palette": [(255, 210, 190), (150, 170, 210)], "horizon": 0.55},
    "santorini_sunset": {"name": "Santorini sunset", "place": "Oia, Greece", "light": "warm golden-hour light",
                         "prompt": "white-washed houses and blue domes of Oia on the caldera cliff above the Aegean Sea at sunset",
                         "palette": [(250, 200, 150), (30, 110, 200)], "horizon": 0.5},
    "swiss_alps_lake": {"name": "Swiss Alps lake", "place": "Lucerne, Switzerland", "light": "clear bright daylight",
                        "prompt": "a calm turquoise alpine lake with snow-capped Swiss Alps and green meadows behind",
                        "palette": [(200, 225, 250), (70, 120, 110)], "horizon": 0.5},
    "paris_eiffel_evening": {"name": "Eiffel Tower evening", "place": "Paris, France", "light": "blue-hour evening light with warm street lamps",
                             "prompt": "the Eiffel Tower lit up at blue hour seen from the Trocadero esplanade",
                             "palette": [(60, 70, 120), (220, 170, 110)], "horizon": 0.6},
    "kyoto_autumn_temple": {"name": "Kyoto in autumn", "place": "Kyoto, Japan", "light": "soft overcast daylight",
                            "prompt": "a traditional wooden temple path framed by red and orange autumn maple trees",
                            "palette": [(230, 120, 70), (90, 60, 50)], "horizon": 0.55},
    "maldives_beach": {"name": "Maldives beach", "place": "Maldives", "light": "bright tropical midday sun",
                       "prompt": "a white-sand beach with crystal-clear turquoise lagoon and overwater villas in the distance",
                       "palette": [(150, 210, 240), (240, 230, 200)], "horizon": 0.5},
    "ladakh_pangong": {"name": "Pangong Lake", "place": "Ladakh, India", "light": "crisp high-altitude daylight",
                       "prompt": "the deep blue Pangong Lake with barren brown Himalayan mountains under a clear sky",
                       "palette": [(120, 170, 230), (150, 120, 90)], "horizon": 0.5},
    "kerala_backwaters": {"name": "Kerala backwaters", "place": "Alleppey, India", "light": "warm late-afternoon light",
                          "prompt": "palm-lined Kerala backwaters with a traditional houseboat on calm green water",
                          "palette": [(230, 210, 160), (40, 90, 60)], "horizon": 0.55},
    "jaipur_hawa_mahal": {"name": "Hawa Mahal", "place": "Jaipur, India", "light": "warm morning light",
                          "prompt": "the pink sandstone facade of the Hawa Mahal palace in Jaipur from the street",
                          "palette": [(240, 170, 140), (180, 110, 90)], "horizon": 0.6},
    "bali_rice_terraces": {"name": "Bali rice terraces", "place": "Ubud, Indonesia", "light": "soft morning light with light mist",
                           "prompt": "lush green Tegallalang rice terraces with coconut palms",
                           "palette": [(200, 220, 190), (60, 120, 50)], "horizon": 0.45},
    "dubai_skyline_dusk": {"name": "Dubai skyline", "place": "Dubai, UAE", "light": "dusk light with city lights coming on",
                           "prompt": "the Dubai skyline with the Burj Khalifa at dusk seen from a waterfront promenade",
                           "palette": [(250, 170, 120), (40, 50, 90)], "horizon": 0.6},
    "new_york_times_square": {"name": "Times Square", "place": "New York, USA", "light": "night city light from billboards",
                              "prompt": "Times Square at night with glowing billboards and yellow taxis, street level",
                              "palette": [(40, 30, 80), (240, 80, 140)], "horizon": 0.6},
    "london_tower_bridge": {"name": "Tower Bridge", "place": "London, UK", "light": "soft overcast daylight",
                            "prompt": "Tower Bridge over the River Thames seen from the riverside walkway",
                            "palette": [(190, 200, 210), (80, 90, 100)], "horizon": 0.55},
    "cappadocia_balloons": {"name": "Cappadocia balloons", "place": "Cappadocia, Turkey", "light": "golden sunrise light",
                            "prompt": "hot-air balloons floating over the fairy chimneys and valleys of Cappadocia at sunrise",
                            "palette": [(250, 190, 140), (160, 110, 90)], "horizon": 0.55},
    "venice_grand_canal": {"name": "Venice canal", "place": "Venice, Italy", "light": "warm late-afternoon light",
                           "prompt": "the Grand Canal in Venice with gondolas and historic palazzos along the water",
                           "palette": [(230, 200, 160), (60, 100, 120)], "horizon": 0.55},
    "studio_grey": {"name": "Studio grey", "place": "Photo studio", "light": "soft studio light",
                    "prompt": "a seamless mid-grey photo studio backdrop with soft vignetting", "palette": [(110, 112, 116), (50, 52, 56)],
                    "horizon": 0.6, "procedural": True},
}

_gen_lock = threading.Lock()


def _dir() -> Path:
    d = get_settings().data_dir / "backgrounds"      # outside the ephemeral store, so it isn't purged
    (d / "custom").mkdir(parents=True, exist_ok=True)
    return d


def _plate_path(key: str) -> Path:
    if key in DESTINATIONS:
        return _dir() / f"{key}.jpg"
    return _dir() / "custom" / f"{key}.jpg"


def _meta_path(key: str) -> Path:
    return _plate_path(key).with_suffix(".json")


def _safe_key(key: str) -> bool:
    return bool(re.fullmatch(r"[a-z0-9_]{1,64}", key))


# ------------------------------------------------------------------ analysis --
def analyze_plate(rgb: np.ndarray, horizon: float | None = None) -> dict:
    """Light metadata the compositor uses to match a person to the scene."""
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    L = lab[..., 0]
    bright = L >= np.percentile(L, 85)
    light = rgb[bright].mean(0) if bright.any() else rgb.reshape(-1, 3).mean(0)
    h, w = L.shape
    left, right = float(L[:, : w // 3].mean()), float(L[:, -w // 3:].mean())
    side = "left" if left > right * 1.12 else "right" if right > left * 1.12 else "front"
    if horizon is None:
        # strongest sustained horizontal edge in the middle band (sea line, skyline, lake edge)
        rows = np.abs(cv2.Sobel(cv2.GaussianBlur(L, (0, 0), 3), cv2.CV_32F, 0, 1)).mean(1)
        band = slice(int(h * 0.3), int(h * 0.75))
        horizon = (int(np.argmax(rows[band])) + band.start) / h
    return {"light_rgb": [round(float(c), 1) for c in light], "brightness": round(float(L.mean()), 1),
            "contrast": round(float(L.std()), 1), "light_side": side, "horizon": round(float(horizon), 3)}


def _save_plate(key: str, img: Image.Image, meta: dict) -> dict:
    img = ImageOps.exif_transpose(img).convert("RGB")          # drops EXIF/GPS too: only pixels are saved
    img.thumbnail((PLATE_MAX, PLATE_MAX))
    img.save(_plate_path(key), "JPEG", quality=92)
    meta = {**meta, **analyze_plate(np.asarray(img), meta.get("horizon")), "key": key, "created": time.time()}
    _meta_path(key).write_text(json.dumps(meta))
    return meta


def _procedural(key: str) -> Image.Image:
    top, bottom = DESTINATIONS[key]["palette"]
    h, w = 1200, 1800
    g = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    yy, xx = np.ogrid[:h, :w]
    vign = 1 - 0.25 * np.clip(((xx - w / 2) / (w / 2)) ** 2 + ((yy - h * 0.45) / (h / 2)) ** 2 - 0.2, 0, 1)
    bg = (np.array(top, np.float32) * (1 - g) + np.array(bottom, np.float32) * g) * vign[..., None]
    return Image.fromarray(np.clip(bg, 0, 255).astype(np.uint8))


# ------------------------------------------------------------------ library ---
def entry(key: str) -> dict | None:
    if key in DESTINATIONS:
        d = DESTINATIONS[key]
        ready = _plate_path(key).is_file() or d.get("procedural", False)
        return {"key": key, "name": d["name"], "place": d["place"], "source": "builtin", "ready": ready,
                "palette": d["palette"], "prompt": d["prompt"]}
    if not _safe_key(key) or not _meta_path(key).is_file():
        return None
    m = json.loads(_meta_path(key).read_text())
    return {"key": key, "name": m.get("name", "My background"), "place": m.get("place", ""), "source": "custom",
            "ready": True, "palette": None, "prompt": m.get("prompt", "")}


def list_templates() -> list[dict]:
    custom = sorted(_dir().joinpath("custom").glob("*.json"), key=lambda p: -p.stat().st_mtime)
    return [e for e in [entry(k) for k in DESTINATIONS] + [entry(p.stem) for p in custom] if e]


def scene_prompt(key: str) -> str | None:
    e = entry(key)
    if not e:
        return None
    return e["prompt"] or e["name"]


def load_plate(key: str) -> tuple[np.ndarray, dict] | None:
    """The plate pixels plus light metadata, or None when the template isn't ready."""
    if not (key in DESTINATIONS or _safe_key(key)):
        return None
    path = _plate_path(key)
    if not path.is_file():
        if key in DESTINATIONS and DESTINATIONS[key].get("procedural"):
            _save_plate(key, _procedural(key), {"name": DESTINATIONS[key]["name"], "horizon": DESTINATIONS[key]["horizon"]})
        else:
            return None
    meta = json.loads(_meta_path(key).read_text()) if _meta_path(key).is_file() else {}
    rgb = np.asarray(Image.open(path).convert("RGB"))
    if "light_rgb" not in meta:
        meta.update(analyze_plate(rgb, DESTINATIONS.get(key, {}).get("horizon")))
    return rgb, meta


def plate_prompt(key: str) -> str:
    d = DESTINATIONS[key]
    return (f"A photorealistic travel photograph of {d['prompt']}, {d['place']}. {d['light'].capitalize()}. "
            "Shot at eye level from about 1.6 m with a 35mm lens, natural colours, true-to-life detail. "
            "The scene is completely empty of people, with open space in the centre foreground where someone could "
            "stand. Landscape 3:2 framing. No text, logos, watermarks or borders.")


def generate_builtin(key: str) -> dict:
    """Create (once) and cache a built-in destination plate with the image model."""
    from app.llm import gemini

    if key not in DESTINATIONS:
        raise KeyError(key)
    d = DESTINATIONS[key]
    with _gen_lock:
        if _plate_path(key).is_file():
            return entry(key)
        img = _procedural(key) if d.get("procedural") else gemini.generate_image(plate_prompt(key))
        if img is None:
            raise RuntimeError("The image model couldn't create this background right now.")
        _save_plate(key, img, {"name": d["name"], "place": d["place"], "horizon": d["horizon"], "generated": True})
    return entry(key)


def add_custom(img: Image.Image, name: str, place: str = "") -> dict:
    key = "c_" + uuid.uuid4().hex[:12]
    _save_plate(key, img, {"name": name or "My background", "place": place, "prompt": f"{name} {place}".strip()})
    return entry(key)


def delete_custom(key: str) -> bool:
    if key in DESTINATIONS or not _safe_key(key) or not _meta_path(key).is_file():
        return False
    _plate_path(key).unlink(missing_ok=True)
    _meta_path(key).unlink(missing_ok=True)
    return True
