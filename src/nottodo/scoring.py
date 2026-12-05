"""Transparent priority scoring. Every point in the score can be explained."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .models import Decision, Task

WEIGHTS = {
    "importance": 22,
    "urgency": 22,
    "impact": 16,
    "cost_of_inaction": 16,
    "quick_win": 8,
    "people_waiting": 8,
    "hard_deadline": 8,
}
assert sum(WEIGHTS.values()) == 100

QUADRANT_SUGGESTION = {
    "do": Decision.do,
    "schedule": Decision.schedule,
    "delegate": Decision.delegate,
    "drop": Decision.drop,
}


@dataclass
class Assessment:
    score: float
    breakdown: list[dict]
    effective_urgency: int
    days_until_due: int | None
    quadrant: str  # do | schedule | delegate | drop (Eisenhower)
    suggested_decision: Decision

    def to_dict(self) -> dict:
        return {
            "score": self.score,
            "score_breakdown": self.breakdown,
            "effective_urgency": self.effective_urgency,
            "days_until_due": self.days_until_due,
            "quadrant": self.quadrant,
            "suggested_decision": self.suggested_decision.value,
        }


def due_urgency(due: date | None, today: date) -> tuple[int, int | None]:
    if due is None:
        return 1, None
    days = (due - today).days
    if days <= 1:
        return 5, days
    if days <= 3:
        return 4, days
    if days <= 7:
        return 3, days
    if days <= 30:
        return 2, days
    return 1, days


def _norm(rating: int) -> float:
    return (rating - 1) / 4


def assess(task: Task, today: date | None = None) -> Assessment:
    today = today or date.today()
    du, days = due_urgency(task.due_date, today)
    eff_urgency = max(task.urgency, du)

    parts: list[tuple[str, float, str]] = []

    def add(factor: str, fraction: float, why: str) -> None:
        parts.append((factor, round(WEIGHTS[factor] * fraction, 1), why))

    add("importance", _norm(task.importance), f"importance {task.importance}/5")
    if days is None:
        why = f"urgency {task.urgency}/5 (no due date)"
    elif days < 0:
        why = f"urgency {eff_urgency}/5 — overdue by {-days} day(s)"
    else:
        why = f"urgency {eff_urgency}/5 — due in {days} day(s)"
    add("urgency", _norm(eff_urgency), why)
    add("impact", _norm(task.impact), f"impact {task.impact}/5")
    add("cost_of_inaction", _norm(task.cost_of_inaction), f"cost of not doing it {task.cost_of_inaction}/5")
    add("quick_win", _norm(6 - task.effort), f"effort {task.effort}/5 (lower effort scores higher)")
    n_waiting = len(task.waiting_on_me)
    add(
        "people_waiting",
        min(n_waiting, 3) / 3,
        f"{n_waiting} waiting on me" + (f": {', '.join(task.waiting_on_me)}" if n_waiting else ""),
    )
    deadline_close = task.hard_deadline and days is not None and days <= 7
    add(
        "hard_deadline",
        1.0 if deadline_close else 0.0,
        "hard deadline within 7 days" if deadline_close else "no hard deadline this week",
    )

    score = round(sum(p for _, p, _ in parts), 1)
    important = task.importance >= 4 or task.impact >= 4
    urgent = eff_urgency >= 4
    if important and urgent:
        quadrant = "do"
    elif important:
        quadrant = "schedule"
    elif urgent:
        quadrant = "delegate"
    else:
        quadrant = "drop"

    return Assessment(
        score=score,
        breakdown=[{"factor": f, "points": p, "why": w} for f, p, w in parts],
        effective_urgency=eff_urgency,
        days_until_due=days,
        quadrant=quadrant,
        suggested_decision=QUADRANT_SUGGESTION[quadrant],
    )
