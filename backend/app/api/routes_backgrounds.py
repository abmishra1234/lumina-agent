"""Background template library for Dream Scenes: built-in destinations and the user's own uploads."""
from __future__ import annotations

import io

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from PIL import Image
from starlette.concurrency import run_in_threadpool

from app.agents import safety
from app.config import get_settings
from app.core.store import load_upload
from app.skills import scenes

router = APIRouter(prefix="/backgrounds", tags=["dream-scene"])


@router.get("")
def list_backgrounds():
    s = get_settings()
    return {"templates": scenes.list_templates(), "can_create": s.has_gemini}


@router.get("/{key}/image")
def background_image(key: str, w: int | None = Query(None, ge=64, le=2560)):
    loaded = scenes.load_plate(key)
    if loaded is None:
        raise HTTPException(404, "This background hasn't been created yet.")
    img = Image.fromarray(loaded[0])
    if w and img.width > w:
        img.thumbnail((w, w * 4))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=86)
    return Response(buf.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "public, max-age=86400"})


@router.post("/{key}/create")
async def create_background(key: str):
    """Create a built-in destination's plate once (text-to-image; no user photo is sent)."""
    if scenes.entry(key) is None or key not in scenes.DESTINATIONS:
        raise HTTPException(404, "Unknown destination.")
    if not get_settings().has_gemini and not scenes.DESTINATIONS[key].get("procedural"):
        raise HTTPException(503, "Creating destination backgrounds needs the cloud image model, which isn't configured.")
    try:
        return await run_in_threadpool(scenes.generate_builtin, key)
    except RuntimeError as exc:
        raise HTTPException(502, str(exc)) from exc


@router.post("")
async def upload_background(file: UploadFile = File(...), name: str = Form(""), place: str = Form("")):
    """Add your own background (a travel photo of a place). Location/camera metadata is removed."""
    s = get_settings()
    data = await file.read()
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"Max upload is {s.max_upload_mb} MB")
    name = safety.sanitize_user_text(name, 60)
    place = safety.sanitize_user_text(place, 60)
    ok, why = safety.check_scene_prompt(f"{name} {place}")
    if not ok:
        raise HTTPException(422, why)
    try:
        img, _ = load_upload(data, False)
    except Exception as exc:
        raise HTTPException(415, f"Unsupported image: {exc}") from exc
    if min(img.size) < 480:
        raise HTTPException(422, "This background is too small; use a photo at least 480 px on the short side.")
    return await run_in_threadpool(scenes.add_custom, img, name, place)


def _compose(img: Image.Image, mode: str, key: str) -> bytes:
    import numpy as np

    from app.skills import classical, matting

    rgb = np.asarray(img.convert("RGB"))
    if mode == "blur":
        alpha = matting.person_alpha(rgb)
        if alpha.max() < 0.5:
            raise ValueError("No person found in the shot.")
        h, w = rgb.shape[:2]
        fg = classical._decontaminate(rgb, alpha)
        bg = classical.big_blur(rgb.astype(np.float32), max(h, w) / 70)
        out = fg * alpha[..., None] + bg * (1 - alpha[..., None])
    else:
        out = classical.dream_composite(rgb, 0.65, {"scene_key": key})
        if out is None:
            raise ValueError("No person found in the shot, so there's nothing to place in the scene.")
    buf = io.BytesIO()
    Image.fromarray(np.clip(out, 0, 255).astype("uint8")).save(buf, "JPEG", quality=93)
    return buf.getvalue()


@router.post("/compose")
async def compose_capture(file: UploadFile = File(...), mode: str = Form("scene"), key: str = Form("")):
    """Blend a just-captured photo with the chosen background into one image.

    Full-resolution, on-device compositing (person matte, edge clean-up, light and depth
    matching). The photo is processed in memory and not stored; the result goes straight
    back to the camera.
    """
    s = get_settings()
    data = await file.read()
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"Max upload is {s.max_upload_mb} MB")
    if mode not in ("scene", "blur"):
        raise HTTPException(422, "Unknown background mode.")
    if mode == "scene":
        entry = scenes.entry(key)
        if entry is None or not entry["ready"]:
            raise HTTPException(422, "That background isn't available.")
    try:
        img, _ = load_upload(data, False)
    except Exception as exc:
        raise HTTPException(415, f"Unsupported image: {exc}") from exc
    try:
        out = await run_in_threadpool(_compose, img, mode, key)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return Response(out, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.delete("/{key}")
def delete_background(key: str):
    if not scenes.delete_custom(key):
        raise HTTPException(404, "Only your own uploaded backgrounds can be deleted.")
    return {"deleted": True}
