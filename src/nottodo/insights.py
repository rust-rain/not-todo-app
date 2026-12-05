"""Learning loop: what really mattered, judged from outcomes and hindsight feedback."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
from math import sqrt
from statistics import mean, median

RATINGS = ["importance", "urgency", "impact", "effort", "cost_of_inaction"]
PREDICTORS = [*RATINGS, "waiting_count", "estimate_minutes"]
# score factor -> (dimension, sign). hard_deadline has no stable per-task signal; kept as is.
FACTOR_SIGNAL = {
    "importance": ("importance", 1),
    "urgency": ("urgency", 1),
    "impact": ("impact", 1),
    "cost_of_inaction": ("cost_of_inaction", 1),
    "quick_win": ("effort", -1),
    "people_waiting": ("waiting_count", 1),
}
MIN_RATED_FOR_WEIGHTS = 8
MIN_FOR_CORRELATION = 4


def pearson(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < MIN_FOR_CORRELATION:
        return None
    mx, my = mean(xs), mean(ys)
    sx = sqrt(sum((x - mx) ** 2 for x in xs))
    sy = sqrt(sum((y - my) ** 2 for y in ys))
    if sx == 0 or sy == 0:
        return None
    return round(sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / (sx * sy), 2)


def _mean(values: list[float]) -> float | None:
    return round(mean(values), 2) if values else None


def _is_human(actor: str) -> bool:
    return actor.startswith("human")


def compute(tasks: list[dict], events: list[dict], weights: dict[str, int]) -> dict:
    done = [t for t in tasks if t["status"] == "done"]
    dropped = [t for t in tasks if t["status"] == "dropped"]
    open_ = [t for t in tasks if t["status"] not in ("done", "dropped")]
    closed = len(done) + len(dropped)

    days_to_done = [
        (datetime.fromisoformat(t["completed_at"]) - datetime.fromisoformat(t["created_at"])).days
        for t in done
        if t.get("completed_at")
    ]
    done_late = [
        t
        for t in done
        if t.get("due_date")
        and t.get("completed_at")
        and datetime.fromisoformat(t["completed_at"]).date() > date.fromisoformat(t["due_date"])
    ]
    outcomes = {
        "done": len(done),
        "dropped": len(dropped),
        "open": len(open_),
        "drop_rate": round(len(dropped) / closed, 2) if closed else None,
        "median_days_to_done": median(days_to_done) if days_to_done else None,
        "done_late": len(done_late),
    }

    done_vs_dropped = [
        {
            "dimension": d,
            "done": _mean([t[d] for t in done]),
            "dropped": _mean([t[d] for t in dropped]),
        }
        for d in RATINGS
    ]

    rated = [t for t in tasks if t.get("hindsight_value") is not None]
    predictors = []
    for d in PREDICTORS:
        pairs = [(t[d], t["hindsight_value"]) for t in rated if t.get(d) is not None]
        r = pearson([p[0] for p in pairs], [p[1] for p in pairs])
        predictors.append({"dimension": d, "r": r, "n": len(pairs)})
    predictors.sort(key=lambda p: (p["r"] is None, -abs(p["r"] or 0)))

    suggested = None
    if len(rated) >= MIN_RATED_FOR_WEIGHTS:
        r_by_dim = {p["dimension"]: p["r"] for p in predictors}
        strengths = {f: max(0.0, (r_by_dim.get(dim) or 0.0) * sign) for f, (dim, sign) in FACTOR_SIGNAL.items()}
        budget = sum(weights[f] for f in FACTOR_SIGNAL)
        total = sum(strengths.values())
        if total > 0:
            suggested = {f: round(budget * s / total) for f, s in strengths.items()}
            suggested["hard_deadline"] = weights["hard_deadline"]

    def group(key: str) -> list[dict]:
        acc: dict[str, dict] = defaultdict(lambda: {"done": 0, "dropped": 0, "open": 0, "_hv": []})
        for t in tasks:
            name = t.get(key) or "(none)"
            bucket = acc[name]
            bucket["done" if t["status"] == "done" else "dropped" if t["status"] == "dropped" else "open"] += 1
            if t.get("hindsight_value") is not None:
                bucket["_hv"].append(t["hindsight_value"])
        rows = [
            {
                "name": k,
                "done": v["done"],
                "dropped": v["dropped"],
                "open": v["open"],
                "mean_hindsight": _mean(v["_hv"]),
            }
            for k, v in acc.items()
        ]
        return sorted(rows, key=lambda r: (-(r["mean_hindsight"] or 0), -(r["done"] + r["open"])))

    # where a human reversed an agent's decision
    overrides = []
    last: dict[int, tuple[str, str]] = {}
    for e in sorted(events, key=lambda e: e["id"]):
        if e["action"] == "create":
            dec = e["changes"].get("fields", {}).get("decision")
            if dec and dec != "undecided":
                last[e["task_id"]] = (dec, e["actor"])
            continue
        change = e["changes"].get("decision")
        if not change:
            continue
        new = change[1]
        prev = last.get(e["task_id"])
        if prev and prev[0] != new and _is_human(e["actor"]) and not _is_human(prev[1]):
            overrides.append(
                {
                    "task_id": e["task_id"],
                    "agent": prev[1],
                    "agent_decision": prev[0],
                    "human_decision": new,
                    "at": e["at"],
                    "why": e["rationale"],
                }
            )
        last[e["task_id"]] = (new, e["actor"])

    regretted = [
        {"id": t["id"], "key": t["key"], "title": t["title"], "note": t.get("hindsight_note", "")}
        for t in dropped
        if t.get("drop_regretted")
    ]

    findings: list[str] = []
    if closed:
        findings.append(f"You closed {closed} task(s): {len(done)} done, {len(dropped)} consciously dropped.")
    for row in done_vs_dropped:
        if row["done"] is not None and row["dropped"] is not None and abs(row["done"] - row["dropped"]) >= 1:
            higher = "finished" if row["done"] > row["dropped"] else "dropped"
            findings.append(
                f"Tasks you {higher} had clearly higher {row['dimension'].replace('_', ' ')} "
                f"({row['done']} done vs {row['dropped']} dropped)."
            )
    best = next((p for p in predictors if p["r"] is not None), None)
    if best:
        findings.append(
            f"Best predictor of hindsight value so far: {best['dimension'].replace('_', ' ')} "
            f"(r = {best['r']}, n = {best['n']})."
        )
    else:
        need = max(0, MIN_FOR_CORRELATION - len(rated))
        findings.append(f"Rate {need or 'a few'} more finished tasks (hindsight value) to see what predicts value.")
    if overrides:
        findings.append(f"You overrode an agent's decision {len(overrides)} time(s) — agents should read these.")
    if regretted:
        findings.append(f"{len(regretted)} dropped task(s) were regretted — check what they have in common.")

    return {
        "findings": findings,
        "outcomes": outcomes,
        "done_vs_dropped": done_vs_dropped,
        "predictors": predictors,
        "rated_tasks": len(rated),
        "current_weights": weights,
        "suggested_weights": suggested,
        "suggested_weights_note": (
            "Derived from correlations with hindsight value; not applied automatically."
            if suggested
            else f"Needs at least {MIN_RATED_FOR_WEIGHTS} tasks with hindsight_value (have {len(rated)})."
        ),
        "by_area": group("area"),
        "by_project": group("project"),
        "overrides": overrides,
        "regretted_drops": regretted,
    }
