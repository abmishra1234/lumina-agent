def test_ai_mode_loop_never_ends_by_itself(client, dark_jpeg):
    r = client.post("/api/sessions", files={"file": ("a.jpg", dark_jpeg, "image/jpeg")})
    assert r.status_code == 200
    v = r.json()
    assert v["stage"] == "select"
    sid = v["session_id"]
    sel = [{"id": i} for i in v["interrupt"]["report"]["auto_best"]] or [{"id": "low_light"}]
    v = client.post(f"/api/sessions/{sid}/select", json={"selections": sel}).json()
    assert v["stage"] == "feedback" and 1 <= len(v["interrupt"]["candidates"]) <= 3
    v = client.post(f"/api/sessions/{sid}/feedback", json={"choose_candidate": 0, "text": "looks great"}).json()
    assert v["stage"] == "select"            # text alone doesn't end; only explicit action
    assert v["suggest_finish"] is True
    assert len(v["versions"]) == 2
    v = client.post(f"/api/sessions/{sid}/select", json={"end_session": True}).json()
    assert v["stage"] == "done" and v["story"]["variants"]
    for var in v["story"]["variants"]:
        assert "#AIEdited" in var["platforms"]["instagram"]["hashtags"]


def test_publish_requires_explicit_confirmation(client, dark_jpeg):
    sid = client.post("/api/sessions", files={"file": ("a.jpg", dark_jpeg, "image/jpeg")}).json()["session_id"]
    cur = client.get(f"/api/sessions/{sid}").json()["current_id"]
    p = client.post("/api/publish/prepare", json={"session_id": sid, "image_id": cur, "platforms": ["instagram"],
                                                  "captions": {"instagram": "hello"}}).json()
    body = {"confirmation_token": p["confirmation_token"], "confirmed": False, "session_id": sid, "variants": p["variants"]}
    assert client.post("/api/publish/confirm", json=body).status_code == 400
    tampered = {**body, "confirmed": True, "variants": {"instagram": {**p["variants"]["instagram"], "caption": "changed"}}}
    assert client.post("/api/publish/confirm", json=tampered).status_code == 403
    body["confirmed"] = True
    assert client.post("/api/publish/confirm", json=body).json()["results"]["instagram"]["status"] == "posted"


def test_goal_image_label_cannot_be_removed_for_posts(client, dark_jpeg):
    sid = client.post("/api/sessions", files={"file": ("a.jpg", dark_jpeg, "image/jpeg")}).json()["session_id"]
    cur = client.get(f"/api/sessions/{sid}").json()["current_id"]
    r = client.post("/api/publish/prepare", json={"session_id": sid, "image_id": cur, "platforms": ["instagram"],
                                                  "captions": {}, "label": "ai_goal", "visible_badge": False})
    assert r.status_code == 422


def test_advance_mode_gates(client, dark_jpeg):
    f = {"file": ("a.jpg", dark_jpeg, "image/jpeg")}
    assert client.post("/api/advance/start", files=f, data={"declared_age": 16, "consent": True}).status_code == 403
    assert client.post("/api/advance/start", files=f, data={"declared_age": 30, "consent": False}).status_code == 400
    # no face visible -> not "exactly one person"
    assert client.post("/api/advance/start", files=f, data={"declared_age": 30, "consent": True}).status_code == 422


def test_blocked_dream_scene_prompt(client, dark_jpeg):
    sid = client.post("/api/sessions", files={"file": ("a.jpg", dark_jpeg, "image/jpeg")}).json()["session_id"]
    r = client.post(f"/api/sessions/{sid}/select", json={"selections": [{"id": "dream_scene"}], "scene_prompt": "a war zone"})
    assert r.status_code == 422


def test_marketplace_blocks_fat_burners(client):
    r = client.post("/api/coach/products", json={"features": ["core_abs"], "budget_inr": 10000}).json()
    assert all(p["category"] != "supplement_banned" for p in r["products"])
    assert all(p["label"] in {"Sponsored", "Affiliate", "Own brand"} for p in r["products"])


def test_share_is_ciphertext_only_and_revocable(client):
    s = client.post("/api/share", json={"ciphertext": "QUJD", "iv": "aXY=", "view_once": True}).json()
    assert client.get(f"/api/share/{s['share_id']}").status_code == 200
    assert client.get(f"/api/share/{s['share_id']}").status_code == 404   # view-once
    s2 = client.post("/api/share", json={"ciphertext": "QUJD", "iv": "aXY="}).json()
    assert client.delete(f"/api/share/{s2['share_id']}", headers={"x-revoke-key": s2["revoke_key"]}).json()["revoked"]


def test_no_cloud_calls_without_consent(monkeypatch):
    from app.core.consent import cloud_ok, cloud_scope
    from app.llm import claude

    monkeypatch.setattr(claude, "_get_client", lambda: object())
    assert cloud_ok() is False
    assert claude.ask_json("s", "p") is None          # gate stops it before the client is used
    with cloud_scope(True):
        assert cloud_ok() is True


def test_critic_block_enforced_server_side(client, dark_jpeg, monkeypatch):
    from app.agents import executor

    real = executor.critique

    def failing(*a, **k):
        v = real(*a, **k)
        return {**v, "passes": False, "identity": 0.4, "reasons": ["forced"]}

    monkeypatch.setattr(executor, "critique", failing)
    sid = client.post("/api/sessions", files={"file": ("a.jpg", dark_jpeg, "image/jpeg")}).json()["session_id"]
    client.post(f"/api/sessions/{sid}/select", json={"selections": [{"id": "low_light"}]})
    v = client.post(f"/api/sessions/{sid}/feedback", json={"choose_candidate": 0}).json()
    assert len(v["versions"]) == 1     # rejected candidate never becomes a version
