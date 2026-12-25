import pytest

from nottodo.demo import seed
from nottodo.service import Conflict, InvalidInput, NotFound

A = "test-agent"


def test_create_requires_actor_and_title(svc):
    with pytest.raises(InvalidInput):
        svc.create({"title": "x"}, "")
    with pytest.raises(InvalidInput):
        svc.create({}, A)


def test_unknown_field_and_bad_enum_are_rejected(svc):
    with pytest.raises(InvalidInput) as e:
        svc.create({"title": "x", "importanse": 5}, A)
    assert any(d["field"] == "importanse" for d in e.value.details)
    with pytest.raises(InvalidInput):
        svc.create({"title": "x", "area": "space"}, A)
    with pytest.raises(InvalidInput):
        svc.create({"title": "x", "importance": 6}, A)


def test_tags_are_normalised(svc):
    t = svc.create({"title": "x", "tags": ["Deep Work", "deep-work", " Email "]}, A)
    assert t.tags == ["deep-work", "email"]


def test_update_records_history_with_diff(svc):
    t = svc.create({"title": "x"}, A)
    svc.update(t.id, {"importance": 5, "project": "P"}, "other-agent", "boss asked")
    events = svc.history(t.id)
    assert [e["action"] for e in events] == ["create", "update"]
    assert events[1]["actor"] == "other-agent"
    assert events[1]["changes"]["importance"] == [3, 5]
    assert events[1]["rationale"] == "boss asked"


def test_noop_update_writes_no_event(svc):
    t = svc.create({"title": "x"}, A)
    svc.update(t.id, {"title": "x"}, A)
    assert len(svc.history(t.id)) == 1


def test_update_rejects_readonly_fields(svc):
    t = svc.create({"title": "x"}, A)
    with pytest.raises(InvalidInput, match="focus_rank"):
        svc.update(t.id, {"focus_rank": 1}, A)


def test_not_found(svc):
    with pytest.raises(NotFound):
        svc.get(99)


def test_decision_needs_rationale(svc):
    t = svc.create({"title": "x"}, A)
    with pytest.raises(InvalidInput):
        svc.decide(t.id, "drop", "", A)
    with pytest.raises(InvalidInput):
        svc.decide(t.id, "maybe", "because", A)


def test_drop_moves_to_dropped_and_back(svc):
    t = svc.create({"title": "x"}, A)
    t = svc.decide(t.id, "drop", "pointless", A)
    assert t.status.value == "dropped"
    t = svc.decide(t.id, "schedule", "changed my mind", A)
    assert t.status.value == "backlog"
    assert t.decision.value == "schedule"


def test_moving_card_to_dropped_sets_decision(svc):
    t = svc.create({"title": "x"}, A)
    t = svc.move(t.id, "dropped", "human:web", "meh")
    assert t.decision.value == "drop"
    assert t.decision_rationale == "meh"
    t = svc.move(t.id, "backlog", "human:web")
    assert t.decision.value == "undecided"


def test_decide_do_and_delegate_move_status(svc):
    t = svc.create({"title": "x"}, A)
    assert svc.decide(t.id, "do", "now", A).status.value == "next"
    u = svc.create({"title": "y"}, A)
    assert svc.decide(u.id, "delegate", "Julia", A).status.value == "waiting"


def test_done_sets_completed_at(svc):
    t = svc.create({"title": "x"}, A)
    t = svc.move(t.id, "done", A)
    assert t.completed_at is not None
    t = svc.move(t.id, "next", A)
    assert t.completed_at is None


def test_upsert_is_idempotent(svc):
    f = {"title": "NVDA earnings", "external_key": "earnings:NVDA:2027-02-25", "due_date": "2027-02-25"}
    t1, created1 = svc.upsert(f, A)
    t2, created2 = svc.upsert({**f, "importance": 4}, A)
    assert created1 and not created2
    assert t1.id == t2.id and t2.importance == 4
    assert len(svc.list()) == 1
    with pytest.raises(Conflict):
        svc.create(f, A)
    with pytest.raises(InvalidInput):
        svc.upsert({"title": "no key"}, A)


def test_dependencies_must_exist_and_block_next(svc):
    with pytest.raises(InvalidInput):
        svc.create({"title": "x", "depends_on": [42]}, A)
    a = svc.create({"title": "a", "importance": 1}, A)
    b = svc.create({"title": "b", "importance": 5, "depends_on": [a.id]}, A)
    ids = [v["id"] for v in svc.next_up()]
    assert b.id not in ids and a.id in ids
    svc.move(a.id, "done", A)
    assert b.id in [v["id"] for v in svc.next_up()]


def test_next_up_order_focus_then_score(svc):
    low = svc.create({"title": "low", "importance": 1}, A)
    high = svc.create({"title": "high", "importance": 5, "urgency": 5}, A)
    other = svc.create({"title": "delegated", "importance": 5, "assignee": "Julia"}, A)
    assert [v["id"] for v in svc.next_up()] == [high.id, low.id]
    svc.set_focus([low.id], "Unblocks everything", A)
    nxt = svc.next_up()
    assert [v["id"] for v in nxt] == [low.id, high.id]
    assert nxt[0]["focus_rank"] == 1 and "agent" in nxt[0]["why_next"]
    assert svc.get(low.id)["status"] == "next"
    assert other.id not in [v["id"] for v in nxt]
    # replacing the focus clears the old one
    svc.set_focus([high.id], "new plan", A)
    assert svc.get(low.id)["focus_rank"] is None


def test_set_focus_validation(svc):
    t = svc.create({"title": "x"}, A)
    with pytest.raises(InvalidInput):
        svc.set_focus([t.id], "", A)
    svc.move(t.id, "done", A)
    with pytest.raises(InvalidInput):
        svc.set_focus([t.id], "why", A)


def test_closing_clears_focus(svc):
    t = svc.create({"title": "x"}, A)
    svc.set_focus([t.id], "go", A)
    assert svc.move(t.id, "done", A).focus_rank is None


def test_list_filters(svc):
    svc.create({"title": "Write report", "project": "Alpha", "tags": ["deep"], "area": "work"}, A)
    svc.create({"title": "Buy milk", "area": "home"}, A)
    d = svc.create({"title": "Old thing"}, A)
    svc.decide(d.id, "drop", "no", A)
    assert len(svc.list()) == 2
    assert len(svc.list(include_closed=True)) == 3
    assert [t["title"] for t in svc.list(project="alpha")] == ["Write report"]
    assert [t["title"] for t in svc.list(area="home")] == ["Buy milk"]
    assert [t["title"] for t in svc.list(tag="deep")] == ["Write report"]
    assert [t["title"] for t in svc.list(q="write REPORT")] == ["Write report"]
    assert [t["title"] for t in svc.list(status="dropped")] == ["Old thing"]


def test_comment(svc):
    t = svc.create({"title": "x"}, A)
    svc.comment(t.id, "found the form online", A)
    assert svc.history(t.id)[-1]["action"] == "comment"


def test_meta(svc):
    svc.create({"title": "x", "project": "P", "tags": ["a"], "waiting_on_me": ["Anna"]}, A)
    m = svc.meta()
    assert m["projects"] == ["P"] and m["tags"] == ["a"] and "Anna" in m["people"]
    assert "dropped" in m["enums"]["status"]


def test_demo_seed(svc):
    assert seed(svc)["seeded"] > 10
    assert seed(svc)["seeded"] == 0  # does not double-seed
    assert svc.next_up()[0]["focus_rank"] == 1


def test_dropping_replaces_the_old_decision_rationale(svc):
    def essential():
        return svc.decide(svc.create({"title": "x"}, A).id, "do", "Essential for the launch", A).id

    t = svc.move(essential(), "dropped", "human:web", "Launch was cancelled")
    assert (t.decision.value, t.decision_rationale) == ("drop", "Launch was cancelled")
    # the same through a plain update of the decision
    t = svc.update(essential(), {"decision": "drop"}, A, "Launch was cancelled")
    assert (t.status.value, t.decision_rationale) == ("dropped", "Launch was cancelled")
    # an explicit decision_rationale wins over the event rationale
    t = svc.update(essential(), {"status": "dropped", "decision_rationale": "Cancelled"}, A, "Triage run")
    assert t.decision_rationale == "Cancelled"
    # no reason given: still never keep the "do" justification
    t = svc.move(essential(), "dropped", "human:web")
    assert t.decision_rationale == "Moved to dropped by human:web"


def test_mixed_timezone_awareness_is_a_validation_error(svc):
    naive, aware = "2026-12-08T09:00:00", "2026-12-08T10:00:00Z"
    for start, end in [(naive, aware), ("2026-12-08T09:00:00+01:00", "2026-12-08T10:00:00")]:
        with pytest.raises(InvalidInput) as e:
            svc.create({"title": "x", "scheduled_start": start, "scheduled_end": end}, A)
        assert "timezone" in e.value.details[0]["problem"]
    t = svc.create({"title": "x", "scheduled_start": naive}, A)
    with pytest.raises(InvalidInput):
        svc.update(t.id, {"scheduled_end": aware}, A)
    # different offsets are fine: they are compared as instants
    svc.update(t.id, {"scheduled_start": "2026-12-08T10:30:00+01:00", "scheduled_end": aware}, A)
