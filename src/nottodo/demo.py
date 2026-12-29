"""Demo data so the board can be reviewed without real tasks. Dates are relative to today."""

from __future__ import annotations

from datetime import datetime, time, timedelta

from .service import TaskService


def seed(svc: TaskService, force: bool = False) -> dict:
    if svc.store.all_tasks() and not force:
        return {"seeded": 0, "note": "Store is not empty; pass --force to add demo tasks anyway."}
    today = svc.today()

    def d(days: int) -> str:
        return (today + timedelta(days=days)).isoformat()

    def at(days: int, hour: int, minute: int = 0) -> str:
        return datetime.combine(today + timedelta(days=days), time(hour, minute)).isoformat()

    inbox_agent = "demo:email-triage-agent"
    cal_agent = "demo:calendar-agent"
    planner = "demo:planning-agent"

    specs: list[tuple[str, dict]] = [
        (
            inbox_agent,
            {
                "title": "Send signed rental contract back to landlord",
                "description": "Landlord emailed the renewed contract; needs signature and scan.",
                "outcome": "Signed PDF sent, confirmation received",
                "due_date": d(1),
                "hard_deadline": True,
                "importance": 5,
                "urgency": 4,
                "impact": 4,
                "effort": 1,
                "cost_of_inaction": 5,
                "energy": "low",
                "context": "admin",
                "doable_in": ["at_home", "on_the_go"],
                "requested_by": "Landlord",
                "waiting_on_me": ["Landlord"],
                "area": "home",
                "project": "Apartment",
                "helps_with": "Keeps the apartment; avoids a contract gap",
                "cost_of_inaction_note": "Contract lapses at month end",
                "tags": ["email", "paperwork"],
                "source": {"kind": "email", "ref": "demo-msg-001"},
                "external_key": "gmail:demo-msg-001",
                "estimate_minutes": 15,
            },
        ),
        (
            inbox_agent,
            {
                "title": "Review Marco's pull request on the pricing service",
                "due_date": d(2),
                "importance": 4,
                "urgency": 4,
                "impact": 3,
                "effort": 2,
                "cost_of_inaction": 3,
                "context": "deep_work",
                "doable_in": ["quiet_focus"],
                "requested_by": "Marco",
                "waiting_on_me": ["Marco", "QA team"],
                "area": "work",
                "project": "Pricing v2",
                "goals": ["Ship pricing v2 in Q1"],
                "tags": ["code-review"],
                "estimate_minutes": 45,
                "source": {"kind": "email", "ref": "demo-msg-002"},
                "external_key": "gmail:demo-msg-002",
            },
        ),
        (
            planner,
            {
                "title": "Write Q1 goals one-pager",
                "description": "Three outcomes for Q1, one page, share with manager.",
                "due_date": d(9),
                "importance": 5,
                "urgency": 2,
                "impact": 5,
                "effort": 3,
                "cost_of_inaction": 4,
                "energy": "high",
                "context": "deep_work",
                "doable_in": ["quiet_focus"],
                "area": "career",
                "project": "Planning 2027",
                "goals": ["Clear priorities for 2027"],
                "helps_with": "Every other decision this quarter gets easier",
                "stakeholders": ["Manager"],
                "tags": ["planning"],
                "estimate_minutes": 120,
            },
        ),
        (
            cal_agent,
            {
                "title": "Listen to NVDA earnings call",
                "description": "Check data-center guidance against my thesis.",
                "scheduled_start": at(4, 22, 0),
                "scheduled_end": at(4, 23, 0),
                "due_date": d(4),
                "importance": 3,
                "urgency": 3,
                "impact": 3,
                "effort": 2,
                "cost_of_inaction": 2,
                "context": "learning",
                "doable_in": ["driving", "at_home"],
                "area": "investing",
                "project": "Portfolio",
                "goals": ["Understand my holdings"],
                "tags": ["earnings", "nvda"],
                "source": {"kind": "earnings", "ref": "NVDA"},
                "external_key": "earnings:NVDA:demo",
            },
        ),
        (
            cal_agent,
            {
                "title": "Skim MSFT earnings call transcript",
                "due_date": d(12),
                "importance": 2,
                "urgency": 2,
                "impact": 2,
                "effort": 2,
                "cost_of_inaction": 1,
                "context": "learning",
                "doable_in": ["driving", "waiting_room"],
                "area": "investing",
                "project": "Portfolio",
                "tags": ["earnings", "msft"],
                "source": {"kind": "earnings", "ref": "MSFT"},
                "external_key": "earnings:MSFT:demo",
            },
        ),
        (
            planner,
            {
                "title": "Book annual health check-up",
                "due_date": d(21),
                "importance": 4,
                "urgency": 2,
                "impact": 4,
                "effort": 1,
                "cost_of_inaction": 4,
                "energy": "low",
                "context": "communication",
                "doable_in": ["driving", "on_the_go", "waiting_room"],
                "area": "health",
                "helps_with": "Catch problems early",
                "tags": ["phone-call"],
                "estimate_minutes": 10,
            },
        ),
        (
            inbox_agent,
            {
                "title": "Answer recruiter about senior role",
                "importance": 2,
                "urgency": 2,
                "impact": 2,
                "effort": 1,
                "cost_of_inaction": 1,
                "doable_in": ["on_the_go", "waiting_room"],
                "area": "career",
                "requested_by": "Recruiter",
                "tags": ["email"],
                "source": {"kind": "email", "ref": "demo-msg-003"},
                "external_key": "gmail:demo-msg-003",
            },
        ),
        (
            inbox_agent,
            {
                "title": "Reorganise photo library",
                "importance": 1,
                "urgency": 1,
                "impact": 1,
                "effort": 4,
                "cost_of_inaction": 1,
                "area": "personal",
                "tags": ["someday"],
            },
        ),
        (
            planner,
            {
                "title": "Prepare slides for team offsite",
                "due_date": d(6),
                "importance": 3,
                "urgency": 3,
                "impact": 3,
                "effort": 3,
                "cost_of_inaction": 3,
                "context": "creative",
                "area": "work",
                "project": "Team offsite",
                "requested_by": "Manager",
                "tags": ["presentation"],
                "estimate_minutes": 180,
            },
        ),
        (
            planner,
            {
                "title": "File expense report for November travel",
                "due_date": d(-2),
                "hard_deadline": True,
                "importance": 3,
                "urgency": 5,
                "impact": 2,
                "effort": 1,
                "cost_of_inaction": 4,
                "energy": "low",
                "context": "admin",
                "doable_in": ["at_home"],
                "area": "finance",
                "cost_of_inaction_note": "~600 EUR not reimbursed",
                "tags": ["paperwork"],
                "estimate_minutes": 20,
            },
        ),
        (
            planner,
            {
                "title": "Learn Rust basics",
                "importance": 2,
                "urgency": 1,
                "impact": 3,
                "effort": 5,
                "cost_of_inaction": 1,
                "context": "learning",
                "area": "learning",
                "goals": ["Stay technically sharp"],
                "tags": ["someday"],
            },
        ),
        (
            inbox_agent,
            {
                "title": "Organise neighbourhood newsletter",
                "importance": 1,
                "urgency": 3,
                "impact": 1,
                "effort": 3,
                "cost_of_inaction": 1,
                "area": "home",
                "requested_by": "Neighbour",
                "tags": ["volunteering"],
            },
        ),
        (
            planner,
            {
                "title": "Renew passport",
                "due_date": d(45),
                "importance": 4,
                "urgency": 1,
                "impact": 4,
                "effort": 2,
                "cost_of_inaction": 5,
                "context": "errand",
                "doable_in": ["on_the_go", "with_child"],
                "area": "admin",
                "hard_deadline": True,
                "cost_of_inaction_note": "No travel in spring without it",
                "tags": ["paperwork"],
            },
        ),
    ]
    created = [svc.create(fields, actor) for actor, fields in specs]
    ids = {t.title: t.id for t in created}

    svc.decide(
        ids["Send signed rental contract back to landlord"],
        "do",
        "Hard deadline tomorrow, 15 minutes of work, landlord waiting.",
        planner,
    )
    svc.decide(
        ids["Review Marco's pull request on the pricing service"],
        "do",
        "Two people blocked on me; small effort.",
        planner,
    )
    svc.decide(
        ids["Write Q1 goals one-pager"],
        "schedule",
        "High impact but not urgent — needs a deep-work block, not a gap between meetings.",
        planner,
    )
    svc.update(
        ids["Write Q1 goals one-pager"],
        {"scheduled_start": f"{d(3)}T09:00:00", "scheduled_end": f"{d(3)}T11:00:00"},
        planner,
        "Blocked Thursday morning for deep work",
    )
    svc.decide(ids["Reorganise photo library"], "drop", "No consequence if never done; 4/5 effort. Not-to-do.", planner)
    svc.decide(ids["Skim MSFT earnings call transcript"], "drop", "Small position; analyst summary is enough.", planner)
    svc.decide(
        ids["Organise neighbourhood newsletter"],
        "delegate",
        "Neighbour asked for help, not for me to own it. Suggested Julia, who offered last time.",
        planner,
    )
    svc.update(ids["Organise neighbourhood newsletter"], {"assignee": "Julia"}, planner)
    svc.decide(
        ids["Learn Rust basics"], "drop", "Nice to have; no goal depends on it this quarter. Revisit in Q3.", planner
    )
    svc.move(ids["Prepare slides for team offsite"], "in_progress", "human:web")
    svc.comment(ids["Prepare slides for team offsite"], "Outline done, 6/12 slides drafted.", "human:web")
    svc.move(ids["Answer recruiter about senior role"], "backlog", inbox_agent)
    svc.update(ids["Book annual health check-up"], {"status": "backlog"}, planner)
    svc.set_focus(
        [
            ids["File expense report for November travel"],
            ids["Send signed rental contract back to landlord"],
            ids["Review Marco's pull request on the pricing service"],
        ],
        "Overdue first, then the hard deadline tomorrow, then unblock Marco and QA.",
        planner,
    )
    svc.save_view(
        "Deep work by project",
        {"x": "project", "y": "impact", "color": "context", "size": "effort"},
        planner,
        "Where my high-impact deep work sits, so I can protect mornings for it.",
    )
    history = _seed_history(svc, today)
    return {"seeded": len(created) + history}


# closed tasks from the past weeks, with hindsight feedback, so Insights has something to learn from
_HISTORY = [
    # title, area, project, imp, urg, impact, effort, cost, waiting, status, hindsight, regret, age, took
    ("Fix production alert noise", "work", "Pricing v2", 4, 4, 4, 2, 4, 2, "done", 5, None, 40, 2),
    ("Prepare quarterly portfolio review", "investing", "Portfolio", 4, 2, 5, 3, 4, 0, "done", 5, None, 35, 6),
    ("Reply to all LinkedIn messages", "career", None, 2, 3, 1, 3, 1, 0, "done", 1, None, 30, 1),
    ("Redesign personal website", "personal", None, 2, 1, 2, 5, 1, 0, "done", 2, None, 60, 20),
    ("Doctor appointment follow-up", "health", None, 5, 3, 5, 1, 5, 0, "done", 5, None, 25, 3),
    ("Write onboarding doc for new hire", "work", "Team offsite", 3, 3, 4, 3, 3, 1, "done", 4, None, 28, 5),
    ("Tax documents for accountant", "finance", None, 5, 4, 4, 2, 5, 1, "done", 5, None, 50, 9),
    ("Attend optional vendor webinar", "work", None, 2, 3, 1, 2, 1, 0, "done", 1, None, 21, 1),
    ("Clean up email folders", "admin", None, 1, 1, 1, 3, 1, 0, "dropped", None, False, 45, 0),
    ("Read three backlog articles", "learning", None, 2, 1, 2, 2, 1, 0, "dropped", None, False, 40, 0),
    ("Renew car insurance comparison", "finance", None, 3, 2, 3, 2, 3, 0, "dropped", None, True, 38, 0),
    ("Plan birthday dinner", "family", None, 4, 3, 4, 2, 4, 1, "done", 4, None, 20, 4),
]


def _seed_history(svc: TaskService, today) -> int:
    agent = "demo:planning-agent"
    for title, area, project, imp, urg, impact, effort, cost, waiting, status, hv, regret, age, took in _HISTORY:
        t = svc.create(
            {
                "title": title,
                "area": area,
                "project": project,
                "importance": imp,
                "urgency": urg,
                "impact": impact,
                "effort": effort,
                "cost_of_inaction": cost,
                "waiting_on_me": [f"Colleague {i + 1}" for i in range(waiting)],
            },
            agent,
        )
        if status == "done":
            svc.move(t.id, "done", "human:web")
        else:
            svc.decide(t.id, "drop", "Low value for the effort.", agent)
        feedback = {"hindsight_value": hv} if hv else {}
        if regret is not None:
            feedback["drop_regretted"] = regret
            if regret:
                feedback["hindsight_note"] = "Premium went up 20% — should have compared."
        if feedback:
            svc.update(t.id, feedback, "human:web", "Hindsight review")
        # backdate so durations look realistic (demo data only)
        data = svc.store.get_task(t.id)
        created = datetime.combine(today - timedelta(days=age), time(9))
        data["created_at"] = created.isoformat()
        if data.get("completed_at"):
            data["completed_at"] = (created + timedelta(days=took)).isoformat()
        with svc.store.transaction():
            svc.store.save_task(data)
    # one human override of an agent decision, so Insights can show it
    t = svc.create({"title": "Join industry meetup panel", "area": "career", "importance": 2, "impact": 2}, agent)
    svc.decide(t.id, "drop", "Low impact, costs an evening.", agent)
    svc.decide(t.id, "do", "Actually good for visibility — I want this.", "human:web")
    return len(_HISTORY) + 1
