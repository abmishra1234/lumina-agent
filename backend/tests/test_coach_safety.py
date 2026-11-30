from app.agents import coach


def test_calorie_floor_never_breached():
    sc = coach.screen({}, 30)
    for sex, w in [("female", 48), ("male", 58), ("neutral", 50)]:
        t = coach.safe_targets({"sex": sex, "weight_kg": w, "height_cm": 160, "age": 30, "activity": "sedentary"}, sc)
        assert t["calories"] >= coach.CAL_FLOOR[sex]


def test_loss_rate_capped_at_one_percent():
    sc = coach.screen({}, 35)
    t = coach.safe_targets({"sex": "male", "weight_kg": 120, "height_cm": 175, "age": 35, "activity": "active"}, sc)
    assert t["weekly_loss_kg"] <= t["max_weekly_loss_kg"] + 1e-6


def test_minor_refused_and_flags_require_doctor():
    assert coach.screen({}, 16)["allowed"] is False
    sc = coach.screen({"heart": True}, 40)
    assert sc["gentle_only"] and "doctor" in sc["message"]


def test_pregnancy_means_no_deficit():
    sc = coach.screen({"pregnant": True}, 31)
    t = coach.safe_targets({"sex": "female", "weight_kg": 70, "height_cm": 162, "age": 31}, sc)
    assert t["weekly_loss_kg"] == 0


def test_plan_has_12_weeks_and_no_banned_protocols():
    sc = coach.screen({}, 30)
    gap = {"features": [{"feature_id": "core_abs", "feature": "abs", "achievability": "A", "time_weeks": [8, 30],
                         "magnitude": {"waist_cm": [-6, -3]}}]}
    p = coach.build_plan({"sex": "male", "weight_kg": 85, "height_cm": 175, "age": 35}, sc, gap)
    assert len(p["weeks"]) == 12
    text = str({k: v for k, v in p.items() if k != "safety"}).lower()  # the safety notice itself names banned items
    assert not any(b in text for b in ("diet pill", "fat burner", "steroid", "laxative"))
    assert "BEGIN:VEVENT" in coach.to_ics(p)
