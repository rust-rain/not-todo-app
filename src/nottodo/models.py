"""Task data model. Strict on purpose: agents write the data, so typos must fail loudly."""

from __future__ import annotations

import re
from datetime import date, datetime
from enum import Enum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Status(str, Enum):
    inbox = "inbox"
    backlog = "backlog"
    next = "next"
    in_progress = "in_progress"
    waiting = "waiting"
    done = "done"
    dropped = "dropped"


OPEN_STATUSES = {Status.inbox, Status.backlog, Status.next, Status.in_progress, Status.waiting}
CLOSED_STATUSES = {Status.done, Status.dropped}


class Decision(str, Enum):
    undecided = "undecided"
    do = "do"
    schedule = "schedule"
    delegate = "delegate"
    drop = "drop"


class Energy(str, Enum):
    low = "low"
    medium = "medium"
    high = "high"


class Context(str, Enum):
    deep_work = "deep_work"
    shallow_work = "shallow_work"
    admin = "admin"
    communication = "communication"
    errand = "errand"
    meeting = "meeting"
    learning = "learning"
    creative = "creative"


class Area(str, Enum):
    work = "work"
    career = "career"
    finance = "finance"
    investing = "investing"
    health = "health"
    family = "family"
    relationships = "relationships"
    home = "home"
    learning = "learning"
    admin = "admin"
    personal = "personal"
    fun = "fun"


class SourceKind(str, Enum):
    manual = "manual"
    agent = "agent"
    email = "email"
    calendar = "calendar"
    earnings = "earnings"
    chat = "chat"
    meeting = "meeting"
    other = "other"


Rating = Annotated[int, Field(ge=1, le=5)]

_TAG_RE = re.compile(r"[^a-z0-9]+")
OPTION_KEY_RE = re.compile(r"^[a-z0-9]+(?:_[a-z0-9]+)*$")

# Neutral default option lists seeded once into SQLite `option_lists`.
# Keeping the mapping generic by dimension lets future editable lists (e.g. areas) reuse it.
DEFAULT_OPTION_LISTS: dict[str, list[tuple[str, str]]] = {
    "doable_in": [
        ("quiet_focus", "Quiet focus"),
        ("driving", "Driving"),
        ("with_child", "With child"),
        ("on_the_go", "On the go"),
        ("waiting_room", "Waiting room"),
        ("at_home", "At home"),
    ],
}
CONFIGURABLE_DIMENSIONS = frozenset(DEFAULT_OPTION_LISTS)


class Link(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str = Field(min_length=1, max_length=120)
    url: str = Field(min_length=1, max_length=2000)


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: SourceKind = SourceKind.manual
    ref: str | None = Field(None, description="ID in the source system, e.g. Gmail message id")
    url: str | None = None


class TaskFields(BaseModel):
    """Everything an agent may set on a task. Used for create, update (merged) and upsert."""

    model_config = ConfigDict(extra="forbid", use_enum_values=False)

    # what
    title: str = Field(min_length=1, max_length=200, description="Short, verb-first: 'Book dentist appointment'")
    description: str = Field("", max_length=20000)
    outcome: str = Field("", max_length=2000, description="Definition of done")

    # workflow
    status: Status = Status.inbox
    decision: Decision = Decision.undecided
    decision_rationale: str = Field("", max_length=4000)

    # time
    due_date: date | None = None
    hard_deadline: bool = Field(False, description="True if missing the due date has real consequences")
    scheduled_start: datetime | None = None
    scheduled_end: datetime | None = None
    estimate_minutes: int | None = Field(None, ge=1, le=60 * 24 * 30)

    # judgement, 1 (low) .. 5 (high)
    importance: Rating = 3
    urgency: Rating = Field(3, description="Agent's view; the effective urgency also considers due_date")
    impact: Rating = 3
    effort: Rating = Field(3, description="1 = minutes, 5 = days of work")
    cost_of_inaction: Rating = Field(3, description="How bad is it if this is never done?")
    energy: Energy = Energy.medium
    context: Context | None = None
    doable_in: list[str] = Field(
        default_factory=list,
        description="Settings where this task can be done well (configurable list, e.g. quiet_focus, driving)",
    )

    # people
    assignee: str = Field("me", min_length=1, max_length=100, description="'me' or the person it is delegated to")
    requested_by: str | None = Field(None, max_length=100)
    waiting_on_me: list[str] = Field(default_factory=list, description="People blocked until I do this")
    waiting_for: list[str] = Field(default_factory=list, description="People I am waiting on")
    stakeholders: list[str] = Field(default_factory=list)

    # why
    project: str | None = Field(None, max_length=100)
    area: Area | None = None
    goals: list[str] = Field(default_factory=list, description="Goals this task serves")
    helps_with: str = Field("", max_length=2000, description="What doing this does for me")
    cost_of_inaction_note: str = Field("", max_length=2000, description="What happens if I never do it")

    # misc
    tags: list[str] = Field(default_factory=list)
    links: list[Link] = Field(default_factory=list)
    source: Source = Field(default_factory=Source)
    external_key: str | None = Field(
        None, max_length=300, description="Stable idempotency key, e.g. 'gmail:<id>' or 'earnings:NVDA:2027-02-25'"
    )
    depends_on: list[int] = Field(default_factory=list)

    # learning loop: feedback after the fact
    hindsight_value: Rating | None = Field(
        None, description="After done/dropped: how much did this really matter? 1 = not at all, 5 = a lot"
    )
    hindsight_note: str = Field("", max_length=2000)
    drop_regretted: bool | None = Field(None, description="For dropped tasks: did dropping it hurt?")

    @field_validator("tags")
    @classmethod
    def _normalise_tags(cls, v: list[str]) -> list[str]:
        out: list[str] = []
        for t in v:
            norm = _TAG_RE.sub("-", t.strip().lower()).strip("-")
            if norm and norm not in out:
                out.append(norm)
        return out

    @field_validator("waiting_on_me", "waiting_for", "stakeholders", "goals")
    @classmethod
    def _strip_list(cls, v: list[str]) -> list[str]:
        out: list[str] = []
        for s in v:
            s = s.strip()
            if s and s not in out:
                out.append(s)
        return out

    @field_validator("doable_in")
    @classmethod
    def _clean_doable_in(cls, v: list[str]) -> list[str]:
        out: list[str] = []
        for s in v:
            norm = s.strip()
            if not norm:
                raise ValueError("doable_in values cannot be empty")
            if norm not in out:
                out.append(norm)
        return out

    @field_validator("project", "requested_by", "external_key")
    @classmethod
    def _blank_to_none(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip()
        return v or None

    @model_validator(mode="after")
    def _check(self) -> TaskFields:
        if self.decision != Decision.undecided and not self.decision_rationale.strip():
            raise ValueError("decision_rationale is required when decision is not 'undecided'")
        if self.scheduled_start and self.scheduled_end:
            if (self.scheduled_start.utcoffset() is None) != (self.scheduled_end.utcoffset() is None):
                raise ValueError(
                    "scheduled_start and scheduled_end must both have a timezone offset (like '+01:00') or both none"
                )
            if self.scheduled_end <= self.scheduled_start:
                raise ValueError("scheduled_end must be after scheduled_start")
        if self.scheduled_end and not self.scheduled_start:
            raise ValueError("scheduled_end requires scheduled_start")
        return self


EDITABLE_FIELDS = frozenset(TaskFields.model_fields)


class Task(TaskFields):
    id: int
    focus_rank: int | None = None
    created_by: str
    updated_by: str
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None

    @property
    def key(self) -> str:
        return f"T-{self.id}"


NUMERIC_DIMENSIONS: dict[str, str] = {
    "importance": "Importance",
    "urgency": "Urgency (agent)",
    "effective_urgency": "Urgency (incl. due date)",
    "impact": "Impact",
    "effort": "Effort",
    "cost_of_inaction": "Cost of not doing",
    "score": "Priority score",
    "days_until_due": "Days until due",
    "estimate_minutes": "Estimate (min)",
    "waiting_count": "People waiting on me",
    "age_days": "Age (days)",
    "hindsight_value": "Hindsight value",
}
CATEGORICAL_DIMENSIONS: dict[str, str] = {
    "project": "Project",
    "area": "Area",
    "status": "Status",
    "decision": "Decision",
    "suggested_decision": "Suggested decision",
    "quadrant": "Eisenhower quadrant",
    "assignee": "Assignee",
    "requested_by": "Requested by",
    "context": "Context",
    "doable_in": "Where to do it",
    "energy": "Energy",
    "source_kind": "Source",
    "hard_deadline": "Hard deadline",
}
MULTI_VALUE_DIMENSIONS = {"doable_in"}
RATING_DIMENSIONS = {
    "importance",
    "urgency",
    "effective_urgency",
    "impact",
    "effort",
    "cost_of_inaction",
    "hindsight_value",
}
DIMENSIONS = {**NUMERIC_DIMENSIONS, **CATEGORICAL_DIMENSIONS}


class ViewConfig(BaseModel):
    """A plot over any dimensions. z set => 3D."""

    model_config = ConfigDict(extra="forbid")
    x: str
    y: str
    z: str | None = None
    color: str | None = None
    size: str | None = None
    scope: str = Field("open", pattern="^(open|closed|all)$")

    @model_validator(mode="after")
    def _known(self) -> ViewConfig:
        for name in ("x", "y", "z", "color"):
            v = getattr(self, name)
            if v is not None and v not in DIMENSIONS:
                raise ValueError(f"{name}: unknown dimension '{v}'. Known: {', '.join(DIMENSIONS)}")
        if self.size is not None and self.size not in NUMERIC_DIMENSIONS:
            raise ValueError(f"size must be a numeric dimension: {', '.join(NUMERIC_DIMENSIONS)}")
        return self


class SavedView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=80)
    description: str = Field("", max_length=1000)
    config: ViewConfig


class Event(BaseModel):
    id: int
    task_id: int
    at: datetime
    actor: str
    action: str
    changes: dict = Field(default_factory=dict)
    rationale: str = ""
