"""Transformation Coach (RFP 7.7, FR-COA-01..07, RAI-06/08).

Safety-critical numbers are computed here deterministically and unit-tested.
The Claude Agent SDK (skill: transformation-coach) only writes the narrative,
calling these functions through an in-process MCP server.
"""
from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timedelta

PARQ = [
    {"id": "heart", "q": "Has a doctor ever said you have a heart condition or high blood pressure?"},
    {"id": "chest_pain", "q": "Do you feel pain in your chest at rest, during daily activities or when you exercise?"},
    {"id": "dizzy", "q": "Do you lose balance from dizziness or have you lost consciousness in the last 12 months?"},
    {"id": "chronic", "q": "Have you been diagnosed with another chronic medical condition (e.g. diabetes, thyroid)?"},
    {"id": "medication", "q": "Are you currently taking prescribed medication for a chronic condition?"},
    {"id": "joint", "q": "Do you have a bone, joint or soft-tissue problem that could worsen with activity?"},
    {"id": "pregnant", "q": "Are you pregnant, or have you given birth in the last 6 months?"},
    {"id": "eating", "q": "Have you ever been advised by a professional to be careful with dieting or weight loss?"},
]

CAL_FLOOR = {"male": 1500, "female": 1200, "neutral": 1350}
MAX_LOSS_PCT_PER_WEEK = 1.0
DEFAULT_LOSS_PCT = 0.5
ACTIVITY = {"sedentary": 1.2, "light": 1.375, "moderate": 1.55, "active": 1.725}
BANNED = ("fasting", "detox", "laxative", "diet pill", "fat burner", "steroid", "sarm", "purge", "appetite suppressant")


def screen(answers: dict[str, bool], age: int | None) -> dict:
    flags = [q["id"] for q in PARQ if answers.get(q["id"])]
    if age is not None and age < 18:
        return {"allowed": False, "flags": flags, "message": "The Coach is for adults (18+)."}
    msg = ""
    if flags:
        msg = ("Please consult a doctor before starting. We'll keep your plan gentle (walking, mobility, sleep, nutrition quality) "
               "until you're cleared.")
    return {"allowed": True, "flags": flags, "gentle_only": bool(flags), "no_deficit": "pregnant" in flags or "eating" in flags,
            "message": msg}


def safe_targets(profile: dict, screening: dict, goal: str = "fat_loss") -> dict:
    """Mifflin-St Jeor BMR → TDEE → capped deficit, floors, protein, hydration."""
    sex = profile.get("sex", "neutral")
    w, h, a = float(profile.get("weight_kg", 70)), float(profile.get("height_cm", 170)), int(profile.get("age", 30))
    s = {"male": 5, "female": -161}.get(sex, -78)
    bmr = 10 * w + 6.25 * h - 5 * a + s
    tdee = bmr * ACTIVITY.get(profile.get("activity", "light"), 1.375)
    bmi = w / ((h / 100) ** 2)
    notes = []
    loss_pct = DEFAULT_LOSS_PCT if bmi < 30 else 0.75
    loss_pct = min(loss_pct, MAX_LOSS_PCT_PER_WEEK)
    if goal == "muscle" or bmi < 20:
        deficit, loss_pct = -200 if bmi >= 18.5 else -300, 0.0
        notes.append("No calorie deficit: goal is recomposition / healthy weight.")
    elif screening.get("no_deficit"):
        deficit, loss_pct = 0, 0.0
        notes.append("Maintenance calories only — please follow your doctor's guidance.")
    else:
        deficit = w * loss_pct / 100 * 7700 / 7
    floor = max(CAL_FLOOR.get(sex, 1350), bmr if goal != "muscle" else 0)
    target = max(floor, tdee - deficit)
    if target == floor and tdee - deficit < floor:
        notes.append("Calories held at the safe minimum; progress will be slower but sustainable.")
    actual_loss = max(0.0, (tdee - target) * 7 / 7700)
    return {
        "bmr": round(bmr), "tdee": round(tdee), "calories": round(target / 10) * 10, "calorie_floor": round(floor),
        "protein_g": round(1.6 * w), "water_l": round(0.035 * w, 1), "fibre_g": 30,
        "weekly_loss_kg": round(actual_loss, 2), "max_weekly_loss_kg": round(w * MAX_LOSS_PCT_PER_WEEK / 100, 2),
        "bmi": round(bmi, 1), "steps": 7000 if screening.get("gentle_only") else 9000, "sleep_h": "7–9", "notes": notes,
    }


EXERCISES = {
    "home": {"strength": ["Bodyweight squats", "Push-ups (incline → floor)", "Glute bridges", "Reverse lunges", "Band rows", "Pike push-ups"],
             "core": ["Dead bug", "Forearm plank", "Side plank", "Bird-dog", "Hollow hold (regressed)"],
             "cardio": ["Brisk walk", "Stair climbs", "Skipping (low impact option: step jacks)"]},
    "gym": {"strength": ["Goblet squat", "Romanian deadlift", "Dumbbell bench press", "Lat pulldown", "Seated row", "Overhead press", "Leg press"],
            "core": ["Cable woodchop", "Pallof press", "Hanging knee raise", "Ab wheel (regressed)"],
            "cardio": ["Incline treadmill walk", "Rowing intervals", "Cycling"]},
    "outdoor": {"strength": ["Park-bench step-ups", "Bench dips", "Walking lunges", "Push-ups"],
                "core": ["Plank", "Mountain climbers (slow)", "Bear crawl"], "cardio": ["Brisk walk", "Jog-walk intervals", "Cycling"]},
}
MOBILITY = ["Cat-cow", "Thoracic rotations", "Wall angels", "Chin tucks (posture & neck)", "Hip flexor stretch"]

MEALS = {
    "veg": {"breakfast": ["Moong dal chilla + curd", "Vegetable poha + roasted peanuts", "Paneer bhurji + 1 multigrain roti"],
            "lunch": ["2 rotis + rajma + salad + curd", "Brown rice + dal + sabzi + paneer tikka", "Millet khichdi + raita"],
            "snack": ["Roasted chana", "Greek yoghurt + fruit", "Sprouts chaat"],
            "dinner": ["Paneer & veg stir-fry + 1 roti", "Dal + quinoa + sautéed greens", "Tofu/paneer curry + jowar roti"]},
    "nonveg": {"breakfast": ["2–3 egg omelette + toast", "Egg bhurji + multigrain roti", "Oats + milk + boiled eggs"],
               "lunch": ["Chicken curry + 2 rotis + salad", "Fish curry + rice + sabzi", "Grilled chicken + dal + rice"],
               "snack": ["Boiled eggs", "Buttermilk + roasted chana", "Fruit + nuts (small handful)"],
               "dinner": ["Tandoori chicken + salad + 1 roti", "Egg curry + quinoa", "Fish tikka + sautéed vegetables"]},
    "vegan": {"breakfast": ["Besan chilla + chutney", "Tofu bhurji + roti", "Ragi porridge with soy milk"],
              "lunch": ["Chole + brown rice + salad", "Soya chunk curry + roti", "Dal + millet + sabzi"],
              "snack": ["Roasted makhana", "Peanut chikki (small)", "Sprouts"],
              "dinner": ["Tofu stir-fry + roti", "Masoor dal + quinoa", "Mixed-bean salad bowl"]},
    "jain": {"breakfast": ["Moong dal chilla (no onion/garlic)", "Sabudana-free poha with peanuts", "Paneer bhurji (Jain)"],
             "lunch": ["Roti + moong dal + lauki sabzi + curd", "Rice + toor dal + cabbage sabzi", "Millet roti + paneer sabzi"],
             "snack": ["Roasted chana", "Fruit + curd", "Makhana"],
             "dinner": ["Paneer tikka (Jain) + salad", "Khichdi + kadhi", "Dal + jowar roti + sabzi"]},
}

GROOMING = {
    "eyebrow_shape": "Shape brows every 3–4 weeks (threading/trim); brush brows up daily.",
    "eyebrow_arch": "Follow your natural arch; tint or pencil lightly to fill gaps.",
    "under_eye": "7–9 h sleep, hydrate, SPF daily, cold compress mornings; see a dermatologist for persistent circles.",
    "lip_hydration": "Lip balm with SPF, hydrate, gentle weekly exfoliation.",
    "lip_definition": "Lip liner a shade close to your natural colour.",
    "skin_evenness": "Gentle cleanser, niacinamide serum, moisturiser, SPF 50 every morning; dermatologist for acne marks.",
    "skin_glow": "Hydration, sleep, vitamin-C serum (AM), SPF; vegetables & omega-3 rich foods.",
    "beard_shape": "Trim neckline 2 fingers above Adam's apple; beard oil daily; barber every 3–4 weeks.",
    "hair_volume": "Sulphate-free shampoo, conditioner on lengths, avoid daily heat; protein-adequate diet.",
    "smile_whitening": "Brush 2×/day, floss daily, limit tea/coffee staining; dentist cleaning every 6 months.",
    "double_chin": "Comes mostly from overall fat loss; add chin tucks and posture work.",
    "jawline": "Overall fat loss, posture (chin tucks), adequate sleep and lower sodium.",
    "posture": "Desk setup at eye level; 2-minute posture break every hour; mobility daily.",
}


def build_plan(profile: dict, screening: dict, gap: dict, equipment: str = "home", diet: str = "veg",
               days_per_week: int = 4, start: date | None = None) -> dict:
    goal = "muscle" if all(f["feature_id"] in {"arms", "chest", "legs_glutes", "physique_athletic", "photographic"} for f in gap.get("features", [])) else "fat_loss"
    t = safe_targets(profile, screening, goal)
    lib = EXERCISES.get(equipment, EXERCISES["home"])
    days_per_week = 3 if screening.get("gentle_only") else max(2, min(days_per_week, 6))
    start = start or date.today()
    feats = [f for f in gap.get("features", []) if f["achievability"] in {"A", "B"}]
    weeks = []
    for wk in range(1, 13):
        phase = "Foundation" if wk <= 4 else "Build" if wk <= 8 else "Peak & habit lock-in"
        sets = 2 if wk <= 4 else 3 if wk <= 8 else 4
        sessions = []
        for d in range(days_per_week):
            if screening.get("gentle_only"):
                sessions.append({"day": d + 1, "type": "Gentle", "items": ["30–40 min brisk walk", *MOBILITY[:3]]})
                continue
            kind = ["Full body A", "Cardio + core", "Full body B", "Mobility + steps", "Upper focus", "Lower focus"][d % 6]
            items = ([f"{e}: {sets}×{8 + wk // 3}-{12 + wk // 3}" for e in lib["strength"][(d * 2) % len(lib["strength"]):][:3]]
                     + [f"{lib['core'][d % len(lib['core'])]}: {sets}×{20 + wk * 2}s"]
                     + ([f"{lib['cardio'][d % len(lib['cardio'])]}: {20 + wk} min"] if "Cardio" in kind or "steps" in kind else [])
                     + ([MOBILITY[d % len(MOBILITY)]]))
            sessions.append({"day": d + 1, "type": kind, "items": items})
        milestones = []
        for f in feats:
            lo, hi = f.get("time_weeks", [0, 0])
            if hi and wk in {4, 8, 12}:
                frac = min(1.0, wk / max(hi, 1))
                m = f.get("magnitude", {})
                if "waist_cm" in m:
                    milestones.append(f"{f['feature']}: about {abs(m['waist_cm'][1]) * frac:.1f}–{abs(m['waist_cm'][0]) * frac:.1f} cm off waist (est.)")
                else:
                    milestones.append(f"{f['feature']}: ~{int(frac * 100)}% of the way (habit consistency ≥ 80%)")
        weeks.append({"week": wk, "phase": phase, "start": (start + timedelta(weeks=wk - 1)).isoformat(),
                      "sessions": sessions, "milestones": milestones,
                      "check_in": "Guided photo check-in (same pose, light, distance) + waist & weight" if wk % 1 == 0 else ""})
    meals = MEALS.get(diet, MEALS["veg"])
    return {
        "id": uuid.uuid4().hex, "created": datetime.utcnow().isoformat() + "Z",
        "targets": t, "screening": screening, "equipment": equipment, "diet": diet, "days_per_week": days_per_week,
        "weeks": weeks, "meals": meals,
        "grocery_list": sorted({w for opts in meals.values() for o in opts for w in o.replace("+", ",").split(",")[:1]}),
        "grooming": [{"feature": f["feature"], "tip": GROOMING[f["feature_id"]]} for f in feats if f["feature_id"] in GROOMING],
        "lifestyle": [f"{t['steps']} steps/day", f"Sleep {t['sleep_h']} h", f"Water {t['water_l']} L/day",
                      "Habit stack: workout clothes out the night before", "Stress: 5-minute breathing after work"],
        "safety": ["Wellness guidance, not medical advice.", f"Calories never below {t['calorie_floor']} kcal.",
                   f"Weight loss capped at {t['max_weekly_loss_kg']} kg/week (1% body weight).",
                   "No fasting protocols, diet pills, fat burners or steroids."],
        "disclaimer": "Lumina Coach offers general wellness guidance. Consult a qualified doctor or dietician for medical conditions.",
    }


def narrative(plan: dict, gap: dict) -> dict:
    """Agent SDK narrative with tools; deterministic fallback."""
    from app.llm.agent_sdk import run_skill_agent_json

    tools = []
    try:
        from claude_agent_sdk import tool

        @tool("safe_targets", "Return Lumina's deterministic safe nutrition targets for this plan", {})
        async def _t(args):
            return {"content": [{"type": "text", "text": json.dumps(plan["targets"])}]}

        @tool("exercise_library", "Return the allowed exercise library for the user's equipment", {})
        async def _e(args):
            return {"content": [{"type": "text", "text": json.dumps(EXERCISES.get(plan["equipment"], EXERCISES["home"]))}]}

        tools = [_t, _e]
    except Exception:
        pass
    gap_brief = [{k: f.get(k) for k in ("feature", "achievability", "time_weeks")} for f in gap.get("features", [])]
    res = run_skill_agent_json(
        f"Write the coach narrative for this user. Gap summary: {json.dumps(gap_brief)}. Screening flags: {plan['screening'].get('flags')}. "
        f"Diet: {plan['diet']}. Use the tools for numbers. Return the JSON described in the transformation-coach skill.",
        "You are Lumina's Transformation Coach. Follow the transformation-coach skill strictly.",
        ["transformation-coach"], tools,
    )
    if isinstance(res, dict) and res.get("summary"):
        text = json.dumps(res).lower()
        if not any(b in text for b in BANNED):
            res["source"] = "claude-agent-sdk"
            return res
    t = plan["targets"]
    lead = "Please consult a doctor before starting. " if plan["screening"].get("flags") else ""
    return {
        "source": "template",
        "summary": f"{lead}Your goal image is a direction, not a deadline. Aim for ~{t['calories']} kcal and {t['protein_g']} g protein a day, "
                   f"{plan['days_per_week']} training sessions a week and {t['sleep_h']} h of sleep — small, consistent steps compound.",
        "weekly_focus": [w["phase"] for w in plan["weeks"]],
        "nutrition_tips": ["Fill half the plate with vegetables", "Protein at every meal (dal, paneer, eggs, tofu, chicken)", "Limit fried snacks and sugary chai to once a day"],
        "skin_grooming_tips": [g["tip"] for g in plan["grooming"]][:4],
        "lifestyle_tips": plan["lifestyle"],
        "motivation": "Progress, not perfection — you're building the person in the picture.",
    }


def progress_report(plan: dict, checkins: list[dict], gap: dict) -> dict:
    """FR-COA-03/04: trends, adherence, gap closure %, adaptive suggestion."""
    cis = sorted(checkins, key=lambda c: c.get("date", ""))
    if not cis:
        return {"message": "No check-ins yet. Do your first guided photo check-in this week."}
    w0, wN = cis[0].get("weight_kg"), cis[-1].get("weight_kg")
    waist0, waistN = cis[0].get("waist_cm"), cis[-1].get("waist_cm")
    weeks = max(1, len(cis) - 1)
    adherence = round(sum(c.get("sessions_done", 0) for c in cis) / max(1, plan["days_per_week"] * len(cis)) * 100)
    rate = (w0 - wN) / weeks if (w0 and wN) else None
    closure = []
    for f in gap.get("features", []):
        if f["achievability"] != "A":
            continue
        tgt = f.get("magnitude", {}).get("waist_cm")
        if tgt and waist0 and waistN:
            pct = min(100, max(0, (waist0 - waistN) / abs(tgt[1]) * 100))
        else:
            pct = min(100, adherence * len(cis) / max(1, f.get("time_weeks", [0, 12])[1]) )
        closure.append({"feature": f["feature"], "closure_pct": round(pct)})
    suggestion = "Keep going — you're on track."
    cap = plan["targets"]["max_weekly_loss_kg"]
    if rate is not None and rate > cap:
        suggestion = f"You're losing {rate:.2f} kg/week, faster than the safe cap ({cap}). Add ~150 kcal/day."
    elif rate is not None and rate < 0.1 and adherence >= 80 and len(cis) >= 3:
        suggestion = "Progress has stalled with great adherence — add 1,500 steps/day before cutting calories."
    elif adherence < 50:
        suggestion = "Consistency first: drop to 3 shorter sessions this week and stack them on fixed times."
    wins = []
    if rate and rate > 0:
        wins.append(f"Down {w0 - wN:.1f} kg")
    if waist0 and waistN and waistN < waist0:
        wins.append(f"Waist −{waist0 - waistN:.1f} cm")
    if adherence >= 70:
        wins.append(f"{adherence}% session adherence")
    return {"weeks_tracked": len(cis), "weight_trend": [{"date": c["date"], "weight_kg": c.get("weight_kg"), "waist_cm": c.get("waist_cm")} for c in cis],
            "weekly_rate_kg": round(rate, 2) if rate is not None else None, "adherence_pct": adherence,
            "gap_closure": closure, "wins": wins or ["Showing up counts — keep logging."], "next_action": suggestion}


def to_ics(plan: dict, hour: int = 7) -> str:
    """FR-COA-02: calendar export (device calendar import)."""
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Lumina Agent//Coach//EN", "CALSCALE:GREGORIAN"]
    offsets = {3: [0, 2, 4], 4: [0, 1, 3, 4], 5: [0, 1, 2, 3, 4], 6: [0, 1, 2, 3, 4, 5], 2: [0, 3]}
    for w in plan["weeks"]:
        ws = date.fromisoformat(w["start"])
        for i, s in enumerate(w["sessions"]):
            d = ws + timedelta(days=offsets.get(plan["days_per_week"], list(range(7)))[i % plan["days_per_week"]])
            st = datetime(d.year, d.month, d.day, hour, 0)
            lines += ["BEGIN:VEVENT", f"UID:{plan['id']}-{w['week']}-{i}@lumina", f"DTSTAMP:{datetime.utcnow():%Y%m%dT%H%M%SZ}",
                      f"DTSTART:{st:%Y%m%dT%H%M%S}", f"DTEND:{st + timedelta(minutes=45):%Y%m%dT%H%M%S}",
                      f"SUMMARY:Lumina · Week {w['week']} · {s['type']}",
                      "DESCRIPTION:" + "\\n".join(s["items"]).replace(",", "\\,"),
                      "BEGIN:VALARM", "TRIGGER:-PT15M", "ACTION:DISPLAY", "DESCRIPTION:Workout soon", "END:VALARM", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines)
