from datetime import date, datetime

from nottodo.models import Task
from nottodo.scoring import assess, due_urgency

TODAY = date(2026, 12, 5)


def make(**kw):
    now = datetime(2026, 12, 5)
    return Task(id=1, title="t", created_by="a", updated_by="a", created_at=now, updated_at=now, **kw)


def test_due_urgency_bands():
    assert due_urgency(None, TODAY) == (1, None)
    assert due_urgency(date(2026, 12, 1), TODAY) == (5, -4)
    assert due_urgency(date(2026, 12, 6), TODAY)[0] == 5
    assert due_urgency(date(2026, 12, 8), TODAY)[0] == 4
    assert due_urgency(date(2026, 12, 12), TODAY)[0] == 3
    assert due_urgency(date(2027, 1, 1), TODAY)[0] == 2
    assert due_urgency(date(2027, 6, 1), TODAY)[0] == 1


def test_score_bounds_and_breakdown_sums():
    lo = assess(make(importance=1, urgency=1, impact=1, cost_of_inaction=1, effort=5), TODAY)
    hi = assess(
        make(
            importance=5,
            urgency=5,
            impact=5,
            cost_of_inaction=5,
            effort=1,
            waiting_on_me=["a", "b", "c"],
            hard_deadline=True,
            due_date=date(2026, 12, 6),
        ),
        TODAY,
    )
    assert lo.score == 0 and hi.score == 100
    assert round(sum(b["points"] for b in hi.breakdown), 1) == hi.score


def test_due_date_raises_effective_urgency():
    a = assess(make(urgency=1, due_date=date(2026, 12, 4)), TODAY)
    assert a.effective_urgency == 5 and "overdue" in a.breakdown[1]["why"]


def test_quadrants():
    assert assess(make(importance=5, urgency=5), TODAY).quadrant == "do"
    assert assess(make(importance=5, urgency=1), TODAY).quadrant == "schedule"
    assert assess(make(importance=1, impact=1, urgency=5), TODAY).quadrant == "delegate"
    assert assess(make(importance=1, impact=1, urgency=1), TODAY).suggested_decision.value == "drop"
