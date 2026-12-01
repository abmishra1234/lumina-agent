import io
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

from app.skills import classical, scenes
from app.skills.vision import identity_similarity

FIXTURE = Path(__file__).resolve().parents[2] / "frontend" / "e2e" / "fixtures" / "portrait.jpg"


def _beach(h=900, w=1350) -> Image.Image:
    yy = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    img = np.array([250, 200, 150], np.float32) * (1 - yy) + np.array([120, 160, 210], np.float32) * yy
    img = np.repeat(img, w, axis=1)
    img[h // 2:int(h * 0.7)] = (40, 110, 150)
    img[int(h * 0.7):] = (225, 200, 160)
    return Image.fromarray(img.astype(np.uint8))


def _jpeg(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "JPEG")
    return buf.getvalue()


@pytest.fixture(scope="module")
def portrait():
    if not FIXTURE.is_file():
        pytest.skip("portrait fixture missing")
    return np.asarray(Image.open(FIXTURE).convert("RGB"))


def test_library_lists_destinations_and_handles_uploads(client):
    r = client.get("/api/backgrounds").json()
    keys = {t["key"] for t in r["templates"]}
    assert {"taj_mahal_sunrise", "santorini_sunset", "studio_grey"} <= keys
    up = client.post("/api/backgrounds", files={"file": ("goa.jpg", _jpeg(_beach()), "image/jpeg")},
                     data={"name": "Goa beach", "place": "Goa"}).json()
    assert up["source"] == "custom" and up["ready"]
    assert client.get(f"/api/backgrounds/{up['key']}/image?w=200").status_code == 200
    assert client.delete(f"/api/backgrounds/{up['key']}").status_code == 200
    assert client.delete("/api/backgrounds/taj_mahal_sunrise").status_code == 404     # built-ins can't be deleted


def test_library_rejects_bad_keys_and_tiny_images(client):
    assert client.get("/api/backgrounds/..%2f..%2fetc/image").status_code == 404
    tiny = _jpeg(Image.new("RGB", (200, 150)))
    assert client.post("/api/backgrounds", files={"file": ("t.jpg", tiny, "image/jpeg")}).status_code == 422


def test_destination_needs_cloud_to_create_but_studio_is_local(client):
    assert client.post("/api/backgrounds/maldives_beach/create").status_code == 503    # no Gemini in tests
    assert client.post("/api/backgrounds/studio_grey/create").json()["ready"]


def test_plate_analysis_reads_the_light():
    meta = scenes.analyze_plate(np.asarray(_beach()))
    assert meta["light_rgb"][0] > meta["light_rgb"][2]      # warm light
    assert 0.3 <= meta["horizon"] <= 0.75


def test_composite_puts_person_in_scene_naturally(portrait):
    t = scenes.add_custom(_beach(), "Test beach")
    try:
        out = classical.dream_composite(portrait, 0.65, {"scene_key": t["key"]})
        assert out.shape == portrait.shape
        assert identity_similarity(portrait, out) >= 0.9                       # same person
        corner = out[:120, -120:].astype(np.float32).mean((0, 1))
        assert corner[0] > corner[2]                                             # background is the warm beach sky now
    finally:
        scenes.delete_custom(t["key"])


def test_dream_scene_session_uses_the_template(client, portrait):
    t = client.post("/api/backgrounds", files={"file": ("b.jpg", _jpeg(_beach()), "image/jpeg")}, data={"name": "Beach"}).json()
    buf = io.BytesIO()
    Image.fromarray(cv2.resize(portrait, (640, 640))).save(buf, "JPEG")
    sid = client.post("/api/sessions", files={"file": ("p.jpg", buf.getvalue(), "image/jpeg")}).json()["session_id"]
    v = client.post(f"/api/sessions/{sid}/select", json={"selections": [{"id": "dream_scene"}], "scene_key": t["key"]}).json()
    steps = v["interrupt"]["plan"]["steps"]
    assert steps and steps[0]["skill"] == "classic-dream-composite"
    assert client.post(f"/api/sessions/{sid}/select", json={"selections": []}).status_code in (200, 409, 422)
    bad = client.post(f"/api/sessions/{client.post('/api/sessions', files={'file': ('p.jpg', buf.getvalue(), 'image/jpeg')}).json()['session_id']}/select",
                      json={"selections": [{"id": "dream_scene"}], "scene_key": "c_doesnotexist"})
    assert bad.status_code == 422
    client.delete(f"/api/backgrounds/{t['key']}")


def test_capture_compose_returns_one_blended_image(client, portrait):
    t = client.post("/api/backgrounds", files={"file": ("b.jpg", _jpeg(_beach()), "image/jpeg")}, data={"name": "Beach"}).json()
    shot = _jpeg(Image.fromarray(portrait))
    r = client.post("/api/backgrounds/compose", files={"file": ("s.jpg", shot, "image/jpeg")}, data={"mode": "scene", "key": t["key"]})
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    out = np.asarray(Image.open(io.BytesIO(r.content)).convert("RGB"))
    assert out.shape == portrait.shape
    corner = out[:120, -120:].astype(np.float32).mean((0, 1))
    assert corner[0] > corner[2]                                  # the beach sky is in the photo itself
    assert identity_similarity(portrait, out) >= 0.9
    blur = client.post("/api/backgrounds/compose", files={"file": ("s.jpg", shot, "image/jpeg")}, data={"mode": "blur"})
    assert blur.status_code == 200
    gone = client.post("/api/backgrounds/compose", files={"file": ("s.jpg", shot, "image/jpeg")}, data={"mode": "scene", "key": "maldives_beach"})
    assert gone.status_code == 422                                 # not created yet
    client.delete(f"/api/backgrounds/{t['key']}")


def test_compose_needs_a_person():
    from app.api.routes_backgrounds import _compose

    empty = Image.fromarray(np.full((600, 800, 3), 120, np.uint8))
    with pytest.raises(ValueError):
        _compose(empty, "blur", "")


def test_session_from_dream_capture_is_labelled_ai_edited(client, portrait):
    buf = io.BytesIO()
    Image.fromarray(cv2.resize(portrait, (640, 640))).save(buf, "JPEG")
    v = client.post("/api/sessions", files={"file": ("p.jpg", buf.getvalue(), "image/jpeg")}, data={"dream_scene": "true"}).json()
    assert "AI-edited" in v["versions"][0]["summary"]
    from app.graph.ai_mode import get_graph

    assert get_graph().get_state({"configurable": {"thread_id": v["session_id"]}}).values["dream_applied"] is True


def test_text_on_clothes_never_becomes_see_through(portrait):
    from app.skills import matting

    shirt = portrait.copy()
    args = ("THINGS FALL", (150, 640), cv2.FONT_HERSHEY_DUPLEX, 1.3)
    cv2.putText(shirt, *args, (250, 250, 250), 7)
    text = np.zeros(shirt.shape[:2], np.uint8)
    cv2.putText(text, *args, 1, 7)
    alpha = matting.person_alpha(shirt)
    assert alpha[text > 0].mean() > 0.95
