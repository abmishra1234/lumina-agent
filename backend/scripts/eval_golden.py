"""Golden-set evaluation harness (RFP §11 KPIs).

Usage: python scripts/eval_golden.py <image_dir> [--cloud] [--csv out.csv]
Runs Detector → auto-best plan → Executor/Critic on each image and reports
quality gain, identity similarity, critic reject rate and latency.
Add a `groups.csv` (filename,skin_tone,age_band,gender) to get fairness slices.
"""
from __future__ import annotations

import argparse
import csv
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image  # noqa: E402

from app.agents import detector, executor, planner  # noqa: E402
from app.core.consent import cloud_scope  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("image_dir", type=Path)
    ap.add_argument("--cloud", action="store_true", help="allow cloud models (needs API keys)")
    ap.add_argument("--csv", type=Path)
    a = ap.parse_args()
    groups = {}
    gfile = a.image_dir / "groups.csv"
    if gfile.exists():
        groups = {r["filename"]: r for r in csv.DictReader(gfile.open())}
    rows = []
    for path in sorted(p for p in a.image_dir.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}):
        img = Image.open(path).convert("RGB")
        img.thumbnail((2048, 2048))
        t0 = time.perf_counter()
        with cloud_scope(a.cloud):
            rep = detector.detect(img)
            plan = planner.build_plan([{"id": i} for i in rep["auto_best"]], a.cloud, True, [])
            res = executor.execute_and_critique(img, img, plan) if plan["steps"] else None
        ms = (time.perf_counter() - t0) * 1000
        best = res["candidates"][res["best_index"]]["critic"] if res else {"quality": rep["overall_score"], "quality_gain": 0, "identity": None, "passes": True}
        base = rep["overall_score"] or 1
        rows.append({"file": path.name, "base": base, "quality": best["quality"], "gain_pct": 100 * best["quality_gain"] / base,
                     "identity": best["identity"], "rejected": not best["passes"], "ms": round(ms), **{k: v for k, v in groups.get(path.name, {}).items() if k != "filename"}})
        print(f"{path.name:40s} gain {rows[-1]['gain_pct']:6.1f}%  id {best['identity']}  {ms:6.0f} ms")
    if not rows:
        sys.exit("no images found")
    ids = [r["identity"] for r in rows if r["identity"] is not None]
    print("\n== KPIs ==")
    print(f"images: {len(rows)}")
    print(f"mean quality gain: {statistics.mean(r['gain_pct'] for r in rows):.1f}%  (target ≥ 25%)")
    if ids:
        print(f"mean identity: {statistics.mean(ids):.3f}  min {min(ids):.3f}  (target ≥ 0.85)")
    print(f"critic reject rate: {100 * sum(r['rejected'] for r in rows) / len(rows):.1f}%")
    print(f"p50 latency: {statistics.median(r['ms'] for r in rows):.0f} ms")
    for key in ("skin_tone", "age_band", "gender"):
        slices = defaultdict(list)
        for r in rows:
            if key in r:
                slices[r[key]].append(r["gain_pct"])
        if slices:
            print(f"fairness by {key}: " + ", ".join(f"{k}={statistics.mean(v):.1f}%" for k, v in sorted(slices.items())))
    if a.csv:
        with a.csv.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)


if __name__ == "__main__":
    main()
