from app.agents import planner
from app.skills.registry import IDENTITY_SENSITIVE, load_skills, skills_for_task


def test_every_manifest_is_commercial_and_has_handler():
    from app.agents.executor import HANDLERS

    for sid, m in load_skills().items():
        assert m.commercial_use, f"{sid} must be cleared for commercial use (MBOM)"
        if sid != "gen-persona-transform":
            assert sid in HANDLERS, f"{sid} has no implementation"


def test_device_preferred_without_cloud_consent():
    d = planner.route("low_light", cloud_allowed=False, allow_identity=True)
    assert d["skill"] == "lowlight-retinex" and d["tier"] == "device"


def test_cloud_only_task_skipped_without_consent():
    d = planner.route("lost_pose", cloud_allowed=False, allow_identity=True)
    assert d["skill"] is None and any("cloud" in r for r in d["reasons"])


def test_identity_edits_blocked_for_groups():
    for task in IDENTITY_SENSITIVE:
        assert planner.route(task, cloud_allowed=True, allow_identity=False)["skill"] is None


def test_plan_is_ordered_denoise_before_upscale_and_light_before_colour():
    p = planner.build_plan([{"id": "super_resolution"}, {"id": "dull_colors"}, {"id": "low_light"}, {"id": "noise"}],
                           False, True, [])
    order = [s["task"] for s in p["steps"]]
    assert order.index("noise") < order.index("super_resolution")
    assert order.index("low_light") < order.index("dull_colors")


def test_fallback_chain_present():
    assert skills_for_task("dream_scene")
    assert "classic-dream-composite" in load_skills()["gen-dream-scene"].fallbacks
