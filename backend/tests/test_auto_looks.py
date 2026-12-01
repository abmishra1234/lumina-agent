from app.agents import planner
from app.skills.registry import CREATIVE, LOOKS, TAXONOMY, looks_catalogue

REPORT = {"deficiencies": [
    {"id": "clutter", "severity": 75, "available": True},
    {"id": "uneven_face_lighting", "severity": 55, "available": True},   # cloud-only (gen-relight)
    {"id": "flat_expression", "severity": 50, "available": True},        # identity edit: never automatic
    {"id": "under_eye", "severity": 45, "available": True},
    {"id": "noise", "severity": 20, "available": True},                  # too mild to auto-fix
]}


def test_auto_scales_intensity_and_skips_what_cannot_run():
    picks = {p["id"]: p["intensity"] for p in planner.auto_selections(REPORT, cloud_allowed=False, allow_identity=True)}
    assert picks["clutter"] == "balanced"     # auto never goes bold
    assert picks["under_eye"] == "subtle"          # portrait touch-ups stay gentle
    assert "uneven_face_lighting" not in picks     # needs cloud, which is off
    assert "flat_expression" not in picks
    assert "noise" not in picks


def test_auto_respects_identity_policy():
    picks = {p["id"] for p in planner.auto_selections(REPORT, cloud_allowed=False, allow_identity=False)}
    assert "under_eye" not in picks


def test_looks_only_reference_known_tasks():
    known = set(TAXONOMY) | set(CREATIVE)
    for look in LOOKS.values():
        assert set(look["tasks"]) <= known
    assert {look["id"] for look in looks_catalogue()} == set(LOOKS)


def test_looks_never_weaken_auto_but_user_picks_win():
    auto = [{"id": "noise", "intensity": "bold"}]
    merged = planner.merge_selections(auto + planner.expand_looks(["crisp_hd"]), [])
    assert {s["id"]: s["intensity"] for s in merged}["noise"] == "bold"
    merged = planner.merge_selections(auto, [{"id": "noise", "intensity": "subtle"}])
    assert merged == [{"id": "noise", "intensity": "subtle"}]


def test_plan_runs_each_skill_once_except_distinct_styles():
    sel = [{"id": t, "intensity": "balanced"} for t in ("clutter", "background_blur", "dull_colors", "washed_out", "warmth")]
    plan = planner.build_plan(sel, cloud_allowed=False, allow_identity=True, protected=[])
    skills = [s["skill"] for s in plan["steps"]]
    assert skills.count("background-bokeh") == 1
    assert skills.count("color-vibrance-grade") == 2   # one vibrance pass + the warm style


def test_auto_adds_gentle_beauty_retouch_for_one_person():
    one = {**REPORT, "people_count": 1}
    picks = {p["id"]: p["intensity"] for p in planner.auto_selections({**one, "deficiencies": REPORT["deficiencies"][:2]}, False, True)}
    assert picks.get("beauty_retouch") == "balanced"
    group = {**REPORT, "people_count": 3}
    assert "beauty_retouch" not in {p["id"] for p in planner.auto_selections(group, False, True)}
    assert "beauty_retouch" not in {p["id"] for p in planner.auto_selections(one, False, allow_identity=False)}


def test_auto_never_crops_and_adds_glow_for_groups():
    report = {"people_count": 2, "deficiencies": [{"id": "off_center", "severity": 80, "available": True},
                                                  {"id": "noise", "severity": 60, "available": True}]}
    picks = {p["id"] for p in planner.auto_selections(report, False, allow_identity=False)}
    assert "off_center" not in picks
    assert "beauty_glow" in picks and "beauty_retouch" not in picks
