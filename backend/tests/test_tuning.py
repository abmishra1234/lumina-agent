import io
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

FIXTURE = Path(__file__).resolve().parents[2] / "frontend" / "e2e" / "fixtures" / "portrait.jpg"


@pytest.fixture(scope="module")
def portrait_jpeg():
    if not FIXTURE.is_file():
        pytest.skip("portrait fixture missing")
    buf = io.BytesIO()
    Image.open(FIXTURE).convert("RGB").resize((640, 640)).save(buf, "JPEG")
    return buf.getvalue()


def _round(client, jpeg, selections):
    sid = client.post("/api/sessions", files={"file": ("p.jpg", jpeg, "image/jpeg")}).json()["session_id"]
    v = client.post(f"/api/sessions/{sid}/select", json={"selections": selections}).json()
    assert v["stage"] == "feedback"
    return sid, v


def test_preview_adjusts_without_committing(client, portrait_jpeg):
    sid, v = _round(client, portrait_jpeg, [{"id": "low_light"}, {"id": "beauty_glow"}])
    steps = v["interrupt"]["plan"]["steps"]
    glow = next(i for i, s in enumerate(steps) if s["task"] == "beauty_glow")
    r = client.post(f"/api/sessions/{sid}/preview", json={"candidate": 0, "steps": [
        {"index": 0, "enabled": False},
        {"index": glow, "strength": 0.9, "controls": {"glow": 1.5, "vignette": 0, "bogus": 9}}]}).json()
    assert r["image_id"] and r["final"] is False and "passes" in r["critic"]
    assert client.get(f"/api/sessions/{sid}/images/{r['image_id']}").status_code == 200
    after = client.get(f"/api/sessions/{sid}").json()
    assert after["stage"] == "feedback" and len(after["versions"]) == 1          # nothing committed


def test_final_preview_can_be_kept_but_quick_one_cannot(client, portrait_jpeg):
    sid, v = _round(client, portrait_jpeg, [{"id": "low_light"}])
    quick = client.post(f"/api/sessions/{sid}/preview", json={"steps": [{"index": 0, "strength": 0.4}]}).json()
    v2 = client.post(f"/api/sessions/{sid}/feedback", json={"use_preview": quick["image_id"]}).json()
    assert len(v2["versions"]) == 1                                                # screen-size previews aren't kept

    sid, v = _round(client, portrait_jpeg, [{"id": "low_light"}])
    final = client.post(f"/api/sessions/{sid}/preview", json={"steps": [{"index": 0, "strength": 0.4}], "final": True}).json()
    assert final["critic"]["passes"]
    v3 = client.post(f"/api/sessions/{sid}/feedback", json={"use_preview": final["image_id"]}).json()
    assert v3["versions"][-1]["id"] == final["image_id"]
    assert v3["current_id"] == final["image_id"]


def test_preview_only_while_a_round_is_waiting(client, portrait_jpeg):
    sid = client.post("/api/sessions", files={"file": ("p.jpg", portrait_jpeg, "image/jpeg")}).json()["session_id"]
    assert client.post(f"/api/sessions/{sid}/preview", json={"steps": []}).status_code == 409


def test_cloud_step_reblends_from_cache_without_calling_the_model(monkeypatch):
    from app.agents import tuner
    from app.core.store import get_store

    store = get_store()
    sid = store.new_session()
    base = np.full((200, 300, 3), 90, np.uint8)
    lit = np.full((200, 300, 3), 170, np.uint8)                                  # what the "cloud relight" produced
    ids = [store.put(sid, Image.fromarray(a)).id for a in (base, base, lit)]
    state = {"current_id": ids[0], "original_id": ids[0],
             "plan": {"steps": [{"task": "relight", "label": "Studio relight", "skill": "gen-relight", "tier": "cloud",
                                 "strength": 0.65, "params": {}, "protected": []}]},
             "candidates": [{"scale": 1.0, "steps": [{"task": "relight", "skill": "gen-relight", "cache": [ids[1], ids[2]]}]}]}
    monkeypatch.setattr("app.skills.generative.gemini.edit_image", lambda *a, **k: pytest.fail("cloud model was called"))
    full = tuner.render(sid, state, 0, [], final=True)["image"].mean()
    half = tuner.render(sid, state, 0, [{"index": 0, "strength": 0.325}], final=True)["image"].mean()
    off = tuner.render(sid, state, 0, [{"index": 0, "enabled": False}], final=True)["image"].mean()
    assert abs(full - 170) < 2 and abs(half - 130) < 2 and abs(off - 90) < 2
    store.delete_session(sid)


def test_controls_change_the_result():
    from app.skills import classical

    if not FIXTURE.is_file():
        pytest.skip("portrait fixture missing")
    rgb = cv2.resize(np.asarray(Image.open(FIXTURE).convert("RGB")), (900, 900))
    a = classical.retouch(rgb, 0.65, {"controls": {"smooth": 0.0, "under_eye": 0.0, "spots": 0.0}})
    b = classical.retouch(rgb, 0.65, {"controls": {"smooth": 2.0}})
    face = classical.skin_mask(rgb) > 0.8
    assert np.abs(a.astype(int) - b.astype(int))[face].mean() > 0.5
    g0 = classical.beauty_glow(rgb, 0.65, {"controls": {"warmth": 0.0}})
    g2 = classical.beauty_glow(rgb, 0.65, {"controls": {"warmth": 2.0}})
    assert (g2[..., 0].astype(int) - g2[..., 2]).mean() > (g0[..., 0].astype(int) - g0[..., 2]).mean()
