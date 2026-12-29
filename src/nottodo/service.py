"""TaskService: the single core every interface (CLI, MCP, REST, UI) goes through."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable
from datetime import date, datetime
from typing import Any

from pydantic import ValidationError

from .insights import compute as compute_insights
from .models import (
    CATEGORICAL_DIMENSIONS,
    CLOSED_STATUSES,
    CONFIGURABLE_DIMENSIONS,
    DEFAULT_OPTION_LISTS,
    EDITABLE_FIELDS,
    MULTI_VALUE_DIMENSIONS,
    NUMERIC_DIMENSIONS,
    OPTION_KEY_RE,
    RATING_DIMENSIONS,
    Area,
    Context,
    Decision,
    Energy,
    SavedView,
    SourceKind,
    Status,
    Task,
    TaskFields,
)
from .scoring import WEIGHTS, assess
from .store import Store


class NotToDoError(Exception):
    status_code = 400

    def __init__(self, message: str, details: Any = None):
        super().__init__(message)
        self.message = message
        self.details = details

    def to_dict(self) -> dict:
        out = {"error": type(self).__name__, "message": self.message}
        if self.details is not None:
            out["details"] = self.details
        return out


class InvalidInput(NotToDoError):
    status_code = 422


class NotFound(NotToDoError):
    status_code = 404


class Conflict(NotToDoError):
    status_code = 409


def _validation_details(e: ValidationError) -> list[dict]:
    return [
        {"field": ".".join(str(p) for p in err["loc"]) or "(task)", "problem": err["msg"]}
        for err in e.errors(include_url=False, include_input=False)
    ]


def _validate(fields: dict) -> TaskFields:
    try:
        return TaskFields.model_validate(fields)
    except ValidationError as e:
        raise InvalidInput(
            "Task data is invalid. Run `nottodo schema` for allowed fields and values.", _validation_details(e)
        ) from None


def _require_actor(actor: str | None) -> str:
    if not actor or not actor.strip():
        raise InvalidInput("An actor is required for every write, e.g. 'claude-code@laptop' or 'human:web'.")
    return actor.strip()


def _now() -> datetime:
    return datetime.now().replace(microsecond=0)


def _normalise_doable_in_filter(values: list[str] | str | None) -> list[str]:
    if values is None:
        return []
    raw_items = [values] if isinstance(values, str) else list(values)
    out: list[str] = []
    for item in raw_items:
        for part in str(item).split(","):
            norm = part.strip()
            if norm and norm not in out:
                out.append(norm)
    return out


def _require_configurable_dimension(dimension: str) -> str:
    dim = (dimension or "").strip()
    if dim not in CONFIGURABLE_DIMENSIONS:
        known = ", ".join(sorted(CONFIGURABLE_DIMENSIONS))
        raise InvalidInput(f"Unknown configurable dimension '{dim}'. Configurable dimensions: {known}.")
    return dim


def _validate_option_key(key: str) -> str:
    k = (key or "").strip()
    if not k or len(k) > 50 or not OPTION_KEY_RE.match(k):
        raise InvalidInput(
            "Option key must be lowercase snake_case (letters, digits, underscores), e.g. 'quiet_focus'."
        )
    return k


def _validate_option_label(label: str | None, fallback_key: str | None = None) -> str:
    lbl = (label or "").strip()
    if not lbl and fallback_key is not None:
        lbl = fallback_key.replace("_", " ").capitalize()
    if not lbl or len(lbl) > 80:
        raise InvalidInput("Option label must be 1..80 characters.")
    return lbl


class TaskService:
    def __init__(
        self,
        store: Store,
        clock: Callable[[], datetime] = _now,
    ):
        self.store = store
        self.clock = clock

    # helpers ------------------------------------------------------------------
    def today(self) -> date:
        return self.clock().date()

    def _load(self, task_id: int) -> Task:
        data = self.store.get_task(task_id)
        if data is None:
            raise NotFound(f"Task T-{task_id} does not exist.")
        return Task.model_validate(data)

    def view(self, task: Task) -> dict:
        out = task.model_dump(mode="json")
        out["key"] = task.key
        out.update(assess(task, self.today()).to_dict())
        # derived dimensions, so every plottable dimension is a plain field (see models.DIMENSIONS)
        out["waiting_count"] = len(task.waiting_on_me)
        out["age_days"] = (self.today() - task.created_at.date()).days
        out["source_kind"] = task.source.kind.value
        return out

    def _check_dependencies(self, deps: Iterable[int], self_id: int | None = None) -> None:
        for dep in deps:
            if dep == self_id:
                raise InvalidInput("A task cannot depend on itself.")
            if self.store.get_task(dep) is None:
                raise InvalidInput(f"depends_on refers to T-{dep}, which does not exist.")

    def _validate_options(self, fields: dict) -> None:
        for dim in CONFIGURABLE_DIMENSIONS:
            values = fields.get(dim) or []
            if not values:
                continue
            allowed = [o["key"] for o in self.store.options(dim)]
            unknown = [v for v in values if v not in allowed]
            if unknown:
                allowed_str = ", ".join(allowed) if allowed else "(none configured)"
                raise InvalidInput(
                    f"Unknown {dim} value(s): {', '.join(unknown)}. Allowed values: {allowed_str}.",
                    [{"field": dim, "problem": f"Unknown value(s): {', '.join(unknown)}. Allowed: {allowed_str}"}],
                )

    @staticmethod
    def _apply_workflow_rules(fields: dict, before: dict | None, given: dict, actor: str, rationale: str) -> None:
        """Keep status and decision consistent. Mutates `fields`; `given` is what the caller sent."""
        before = before or {}
        status_changed = fields.get("status") != before.get("status")
        decision_changed = fields.get("decision") != before.get("decision")
        newly_dropped = (decision_changed and fields["decision"] == Decision.drop.value) or (
            status_changed and fields["status"] == Status.dropped.value and fields["decision"] != Decision.drop.value
        )

        if newly_dropped:
            fields["status"] = Status.dropped.value
            fields["decision"] = Decision.drop.value
            if "decision_rationale" not in given or not fields["decision_rationale"].strip():
                # what is there justified an earlier decision, so it can't explain the drop
                fields["decision_rationale"] = (rationale or "").strip() or f"Moved to dropped by {actor}"
        elif (
            decision_changed
            and before.get("status") == Status.dropped.value
            and fields["status"] == Status.dropped.value
        ):
            # un-dropping via a new decision
            fields["status"] = Status.backlog.value
        elif (
            status_changed
            and before.get("status") == Status.dropped.value
            and fields["decision"] == Decision.drop.value
        ):
            # un-dropping by moving the card: the old "drop" verdict no longer holds
            fields["decision"] = Decision.undecided.value

    def _finalise(self, data: dict, before: dict | None, now: datetime) -> None:
        status = data["status"]
        was_done = (before or {}).get("status") == Status.done.value
        if status == Status.done.value and not was_done:
            data["completed_at"] = now.isoformat()
        elif status != Status.done.value:
            data["completed_at"] = None
        if Status(status) in CLOSED_STATUSES:
            data["focus_rank"] = None

    # writes -------------------------------------------------------------------
    def create(self, fields: dict, actor: str, rationale: str = "") -> Task:
        actor = _require_actor(actor)
        validated = _validate(fields).model_dump(mode="json")
        self._apply_workflow_rules(validated, None, fields, actor, rationale)
        validated = _validate(validated).model_dump(mode="json")
        with self.store.transaction():
            self._validate_options(validated)
            if validated.get("external_key") and self.store.find_by_external_key(validated["external_key"]):
                raise Conflict(
                    f"A task with external_key '{validated['external_key']}' already exists. Use upsert to update it."
                )
            self._check_dependencies(validated["depends_on"])
            now = self.clock()
            data = {
                **validated,
                "focus_rank": None,
                "created_by": actor,
                "updated_by": actor,
                "created_at": now.isoformat(),
                "updated_at": now.isoformat(),
                "completed_at": None,
            }
            self._finalise(data, None, now)
            task_id = self.store.insert_task(data)
            self.store.add_event(task_id, now.isoformat(), actor, "create", {"fields": validated}, rationale)
        return self._load(task_id)

    def update(self, task_id: int, patch: dict, actor: str, rationale: str = "", action: str = "update") -> Task:
        actor = _require_actor(actor)
        if not isinstance(patch, dict) or not patch:
            raise InvalidInput("Update needs a non-empty object of fields to change.")
        unknown = sorted(set(patch) - EDITABLE_FIELDS)
        if unknown:
            hint = " Use set_focus to change focus_rank." if "focus_rank" in unknown else ""
            raise InvalidInput(f"Unknown or read-only field(s): {', '.join(unknown)}.{hint}")
        with self.store.transaction():
            current = self._load(task_id)
            before = current.model_dump(mode="json")
            editable_before = {k: before[k] for k in EDITABLE_FIELDS}
            merged = _validate({**editable_before, **patch}).model_dump(mode="json")
            self._apply_workflow_rules(merged, editable_before, patch, actor, rationale)
            merged = _validate(merged).model_dump(mode="json")
            self._validate_options(merged)
            if merged.get("external_key") != before.get("external_key") and merged.get("external_key"):
                other = self.store.find_by_external_key(merged["external_key"])
                if other and other["id"] != task_id:
                    raise Conflict(f"external_key '{merged['external_key']}' is already used by T-{other['id']}.")
            self._check_dependencies(merged["depends_on"], task_id)

            changes = {k: [editable_before[k], merged[k]] for k in EDITABLE_FIELDS if editable_before[k] != merged[k]}
            if not changes:
                return current
            now = self.clock()
            data = {**before, **merged, "updated_by": actor, "updated_at": now.isoformat()}
            self._finalise(data, before, now)
            if data["focus_rank"] != before["focus_rank"]:
                changes["focus_rank"] = [before["focus_rank"], data["focus_rank"]]
            self.store.save_task(data)
            self.store.add_event(task_id, now.isoformat(), actor, action, changes, rationale)
        return self._load(task_id)

    def upsert(self, fields: dict, actor: str, rationale: str = "") -> tuple[Task, bool]:
        """Create or update by external_key. Returns (task, created)."""
        key = (fields or {}).get("external_key")
        if not key or not str(key).strip():
            raise InvalidInput("upsert requires external_key, e.g. 'gmail:<message-id>'.")
        with self.store.transaction():  # lookup and write together, or two agents could both create it
            existing = self.store.find_by_external_key(str(key).strip())
            if existing is None:
                return self.create(fields, actor, rationale), True
            patch = {k: v for k, v in fields.items() if k != "external_key"}
            if not patch:
                return Task.model_validate(existing), False
            return self.update(existing["id"], patch, actor, rationale, action="upsert"), False

    def decide(self, task_id: int, decision: str, rationale: str, actor: str) -> Task:
        try:
            d = Decision(decision)
        except ValueError:
            raise InvalidInput(f"decision must be one of: {', '.join(x.value for x in Decision)}") from None
        if d != Decision.undecided and not (rationale or "").strip():
            raise InvalidInput("A rationale is required for a decision. Say *why* in one or two sentences.")
        patch: dict[str, Any] = {"decision": d.value, "decision_rationale": rationale}
        with self.store.transaction():  # the new status depends on the current one
            current = self._load(task_id)
            if d == Decision.do and current.status in (Status.inbox, Status.backlog):
                patch["status"] = Status.next.value
            elif d == Decision.schedule and current.status == Status.inbox:
                patch["status"] = Status.backlog.value
            elif d == Decision.delegate and current.status in (Status.inbox, Status.backlog, Status.next):
                patch["status"] = Status.waiting.value
            if current.status == Status.dropped and d != Decision.drop:
                patch["status"] = Status.backlog.value
            return self.update(task_id, patch, actor, rationale, action="decide")

    def move(self, task_id: int, status: str, actor: str, rationale: str = "") -> Task:
        return self.update(task_id, {"status": status}, actor, rationale, action="move")

    def comment(self, task_id: int, text: str, actor: str) -> dict:
        actor = _require_actor(actor)
        if not text or not text.strip():
            raise InvalidInput("Comment text is empty.")
        self._load(task_id)
        now = self.clock()
        with self.store.transaction():
            self.store.add_event(task_id, now.isoformat(), actor, "comment", {}, text.strip())
            return self.store.events(task_id)[-1]

    def set_focus(self, task_ids: list[int], rationale: str, actor: str) -> list[dict]:
        """Replace the agent-selected focus list with `task_ids`, in order."""
        actor = _require_actor(actor)
        if not (rationale or "").strip():
            raise InvalidInput("set_focus needs a rationale explaining why these tasks come next.")
        if len(set(task_ids)) != len(task_ids):
            raise InvalidInput("task_ids contains duplicates.")
        with self.store.transaction():
            now = self.clock().isoformat()
            tasks = [self._load(i) for i in task_ids]
            for t in tasks:
                if t.status in CLOSED_STATUSES:
                    raise InvalidInput(f"{t.key} is {t.status.value}; only open tasks can be focused.")
            wanted = {t.id: rank for rank, t in enumerate(tasks, start=1)}
            for data in self.store.all_tasks():
                old = data.get("focus_rank")
                new = wanted.get(data["id"])
                changes: dict[str, list] = {}
                if old != new:
                    changes["focus_rank"] = [old, new]
                    data["focus_rank"] = new
                if new is not None and data["status"] in (Status.inbox.value, Status.backlog.value):
                    changes["status"] = [data["status"], Status.next.value]
                    data["status"] = Status.next.value
                if changes:
                    data["updated_by"] = actor
                    data["updated_at"] = now
                    self.store.save_task(data)
                    self.store.add_event(data["id"], now, actor, "focus", changes, rationale)
        return self.next_up()

    # reads --------------------------------------------------------------------
    def get(self, task_id: int) -> dict:
        return self.view(self._load(task_id))

    def history(self, task_id: int) -> list[dict]:
        self._load(task_id)
        return self.store.events(task_id)

    def recent_activity(self, limit: int = 50) -> list[dict]:
        return self.store.events(None, limit)

    def _tasks(self) -> list[Task]:
        return [Task.model_validate(d) for d in self.store.all_tasks()]

    def list(
        self,
        status: list[str] | str | None = None,
        project: str | None = None,
        area: str | None = None,
        assignee: str | None = None,
        tag: str | None = None,
        q: str | None = None,
        decision: str | None = None,
        doable_in: list[str] | str | None = None,
        doable_in_unset: bool = False,
        include_closed: bool = False,
        sort: str = "score",
    ) -> list[dict]:
        statuses = {status} if isinstance(status, str) else set(status or [])
        wanted_doable = _normalise_doable_in_filter(doable_in)
        if wanted_doable and doable_in_unset:
            raise InvalidInput("Cannot combine doable_in with doable_in_unset.")
        wanted_doable_set = set(wanted_doable)
        out = []
        for t in self._tasks():
            if statuses:
                if t.status.value not in statuses:
                    continue
            elif not include_closed and t.status in CLOSED_STATUSES:
                continue
            if project and (t.project or "").lower() != project.lower():
                continue
            if area and (t.area.value if t.area else None) != area:
                continue
            if assignee and t.assignee.lower() != assignee.lower():
                continue
            if tag and tag.lower() not in t.tags:
                continue
            if decision and t.decision.value != decision:
                continue
            if doable_in_unset and t.doable_in:
                continue
            if wanted_doable_set and not (set(t.doable_in) & wanted_doable_set):
                continue
            if q:
                hay = " ".join(
                    [
                        t.title,
                        t.description,
                        t.outcome,
                        t.project or "",
                        t.helps_with,
                        " ".join(t.tags),
                        " ".join(t.goals),
                    ]
                ).lower()
                if not all(word in hay for word in q.lower().split()):
                    continue
            out.append(self.view(t))
        if sort == "score":
            out.sort(key=lambda v: (-v["score"], v["id"]))
        elif sort == "due":
            out.sort(key=lambda v: (v["due_date"] is None, v["due_date"] or "", -v["score"]))
        else:
            out.sort(key=lambda v: v["id"])
        return out

    def next_up(self, limit: int = 10, **filters: Any) -> list[dict]:
        """What should I do next? Agent focus first (in order), then by score."""
        tasks = {t.id: t for t in self._tasks()}
        candidates = []
        for t in tasks.values():
            if t.status in CLOSED_STATUSES or t.status == Status.waiting:
                continue
            if t.assignee.lower() != "me":
                continue
            if t.decision in (Decision.drop, Decision.delegate):
                continue
            if any(dep in tasks and tasks[dep].status != Status.done for dep in t.depends_on):
                continue
            candidates.append(t)
        allowed_ids = {v["id"] for v in self.list(**filters)} if filters else None
        views = [self.view(t) for t in candidates if allowed_ids is None or t.id in allowed_ids]
        views.sort(key=lambda v: (v["focus_rank"] is None, v["focus_rank"] or 0, -v["score"], v["id"]))
        for rank, v in enumerate(views[:limit], start=1):
            v["rank"] = rank
            v["why_next"] = (
                f"Selected by an agent (focus #{v['focus_rank']})" if v["focus_rank"] else f"Score {v['score']}/100"
            )
        return views[:limit]

    # saved views (Explore) -------------------------------------------------------
    def list_views(self) -> list[dict]:
        return [{**v, "builtin": True} for v in PRESET_VIEWS] + [{**v, "builtin": False} for v in self.store.views()]

    def save_view(self, name: str, config: dict, actor: str, description: str = "") -> dict:
        actor = _require_actor(actor)
        try:
            view = SavedView(name=name.strip() if name else "", description=description, config=config)
        except ValidationError as e:
            raise InvalidInput("View is invalid. See `dimensions` for allowed axes.", _validation_details(e)) from None
        if view.name in {p["name"] for p in PRESET_VIEWS}:
            raise Conflict(f"'{view.name}' is a built-in view; pick another name.")
        data = {
            **view.model_dump(mode="json"),
            "created_by": actor,
            "updated_at": self.clock().isoformat(),
        }
        with self.store.transaction():
            self.store.save_view(data)
        return {**data, "builtin": False}

    def delete_view(self, name: str, actor: str) -> dict:
        _require_actor(actor)
        with self.store.transaction():
            if not self.store.delete_view(name):
                raise NotFound(f"No saved view named '{name}'.")
        return {"deleted": name}

    # configurable option lists ---------------------------------------------------
    def option_lists_map(self) -> dict[str, list[dict]]:
        return {dim: self.list_options(dim) for dim in sorted(CONFIGURABLE_DIMENSIONS)}

    def list_options(self, dimension: str = "doable_in") -> list[dict]:
        dim = _require_configurable_dimension(dimension)
        counts: Counter[str] = Counter()
        for t in self._tasks():
            values = getattr(t, dim, None) or []
            if isinstance(values, list):
                counts.update(values)
            elif values:
                counts[str(values)] += 1
        return [{**opt, "task_count": counts.get(opt["key"], 0)} for opt in self.store.options(dim)]

    def add_option(self, dimension: str, key: str, actor: str, label: str | None = None) -> dict:
        _require_actor(actor)
        dim = _require_configurable_dimension(dimension)
        k = _validate_option_key(key)
        lbl = _validate_option_label(label, fallback_key=k)
        with self.store.transaction():
            if self.store.get_option(dim, k):
                raise Conflict(f"Option '{k}' already exists in '{dim}'.")
            pos = self.store.next_option_position(dim)
            self.store.insert_option(dim, k, lbl, pos)
        return {"key": k, "label": lbl, "position": pos, "task_count": 0}

    def rename_option(
        self,
        dimension: str,
        old_key: str,
        actor: str,
        new_key: str | None = None,
        label: str | None = None,
    ) -> dict:
        actor = _require_actor(actor)
        dim = _require_configurable_dimension(dimension)
        old = (old_key or "").strip()
        with self.store.transaction():
            existing = self.store.get_option(dim, old)
            if existing is None:
                raise NotFound(f"Option '{old}' does not exist in '{dim}'.")
            target_key = _validate_option_key(new_key) if new_key is not None and new_key.strip() else old
            target_label = _validate_option_label(label) if label is not None else existing["label"]
            if target_key != old and self.store.get_option(dim, target_key):
                raise Conflict(f"Option '{target_key}' already exists in '{dim}'.")
            self.store.update_option(dim, old, target_key, target_label)
            migrated = 0
            if target_key != old:
                now = self.clock().isoformat()
                for data in self.store.all_tasks():
                    vals = data.get(dim)
                    if isinstance(vals, list) and old in vals:
                        new_vals: list[str] = []
                        for v in vals:
                            mapped = target_key if v == old else v
                            if mapped not in new_vals:
                                new_vals.append(mapped)
                        data[dim] = new_vals
                        data["updated_by"] = actor
                        data["updated_at"] = now
                        self.store.save_task(data)
                        self.store.add_event(
                            data["id"],
                            now,
                            actor,
                            "rename_option",
                            {dim: [vals, new_vals]},
                            f"Renamed {dim} option '{old}' to '{target_key}'",
                        )
                        migrated += 1
            updated = self.store.get_option(dim, target_key) or existing
            task_count = sum(1 for t in self._tasks() if target_key in (getattr(t, dim, None) or []))
        return {**updated, "task_count": task_count, "migrated_tasks": migrated}

    def delete_option(self, dimension: str, key: str, actor: str) -> dict:
        _require_actor(actor)
        dim = _require_configurable_dimension(dimension)
        k = (key or "").strip()
        with self.store.transaction():
            if not self.store.get_option(dim, k):
                raise NotFound(f"Option '{k}' does not exist in '{dim}'.")
            in_use = sum(1 for t in self._tasks() if k in (getattr(t, dim, None) or []))
            if in_use > 0:
                raise Conflict(
                    f"Cannot delete '{k}': {in_use} task(s) still use it. "
                    "Rename it or remove it from those tasks first."
                )
            self.store.delete_option(dim, k)
        return {"deleted": k, "dimension": dim}

    def _restore_option_lists(self, option_lists: Any) -> None:
        if not isinstance(option_lists, dict):
            raise InvalidInput("option_lists must be an object mapping dimension names to option lists.")
        for dim, entries in option_lists.items():
            d = _require_configurable_dimension(dim)
            if not isinstance(entries, list):
                raise InvalidInput(f"option_lists.{d} must be a list of option objects.")
            for entry in entries:
                if not isinstance(entry, dict) or "key" not in entry:
                    raise InvalidInput(f"Each entry in option_lists.{d} must be an object with a 'key'.")
                k = _validate_option_key(entry.get("key", ""))
                lbl = _validate_option_label(entry.get("label"), fallback_key=k)
                existing = self.store.get_option(d, k)
                if existing is None:
                    pos = self.store.next_option_position(d)
                    self.store.insert_option(d, k, lbl, pos)
                elif existing["label"] != lbl:
                    self.store.update_option(d, k, k, lbl)

    # import / export ---------------------------------------------------------------
    def import_tasks(
        self,
        items: Any,
        actor: str,
        rationale: str = "Imported",
        option_lists: dict[str, Any] | None = None,
    ) -> dict:
        """Create tasks from a list of field objects; items with external_key are upserted.
        One bad item doesn't stop the rest: failures are reported with their index.

        Tasks get new ids here. If items carry an `id` (exports do), every `depends_on` in the file
        refers to those ids and is translated; otherwise it refers to tasks that already exist."""
        actor = _require_actor(actor)
        if isinstance(items, dict):
            if option_lists is None and "option_lists" in items:
                option_lists = items["option_lists"]
            if isinstance(items.get("tasks"), list):
                items = items["tasks"]
        if not isinstance(items, list):
            raise InvalidInput('Import expects a JSON list of tasks, or {"tasks": [...]}.')
        created, updated, failed = [], [], []

        def fail(index: int, error: NotToDoError) -> None:
            item = items[index]
            title = item.get("title") if isinstance(item, dict) else None
            failed.append({"index": index, "title": title, "error": error.message, "details": error.details})

        has_ids = any(isinstance(f, dict) and "id" in f for f in items)
        new_ids: dict[int, int] = {}  # id in the file -> id here
        dependencies: list[tuple[int, Task, list[int]]] = []  # restored once every task exists
        with self.store.transaction():
            if option_lists is not None:
                self._restore_option_lists(option_lists)
            for i, item in enumerate(items):
                try:
                    if not isinstance(item, dict):
                        raise InvalidInput("Each task must be an object.")
                    fields = dict(item)
                    source_id = fields.pop("id", None)
                    if "id" in item and type(source_id) is not int:
                        raise InvalidInput("id must be a number: the task's id in the system it was exported from.")
                    if source_id in new_ids:
                        raise InvalidInput(f"id {source_id} is used by more than one task in this import.")
                    depends_on = None
                    if has_ids and "depends_on" in fields:
                        depends_on = _validate({"title": "-", "depends_on": fields.pop("depends_on")}).depends_on
                    if fields.get("external_key"):
                        task, was_created = self.upsert(fields, actor, rationale)
                    else:
                        task, was_created = self.create(fields, actor, rationale), True
                    (created if was_created else updated).append(task.key)
                    if source_id is not None:
                        new_ids[source_id] = task.id
                    if depends_on is not None:
                        dependencies.append((i, task, depends_on))
                except NotToDoError as e:
                    fail(i, e)
            for i, task, depends_on in dependencies:
                try:
                    known = [new_ids[d] for d in depends_on if d in new_ids]
                    self.update(task.id, {"depends_on": known}, actor, rationale)
                    missing = [str(d) for d in depends_on if d not in new_ids]
                    if missing:
                        raise InvalidInput(
                            f"Imported as {task.key}, but without its dependency on task(s) {', '.join(missing)} "
                            "of the file, which were not imported."
                        )
                except NotToDoError as e:
                    fail(i, e)
        return {"created": created, "updated": updated, "failed": sorted(failed, key=lambda f: f["index"])}

    def export_tasks(self, include_closed: bool = True) -> dict:
        """Every task's id and editable fields, in the format import_tasks reads. Default values are
        included: an upsert leaves omitted fields alone, so a restore could not reset them.
        Without closed tasks, dependencies on them are left out too."""
        with self.store.read_snapshot():
            tasks = [t for t in self._tasks() if include_closed or t.status not in CLOSED_STATUSES]
            option_lists = {
                dim: [
                    {"key": o["key"], "label": o["label"], "position": o["position"]} for o in self.store.options(dim)
                ]
                for dim in sorted(CONFIGURABLE_DIMENSIONS)
            }
        exported = {t.id for t in tasks}
        out = []
        for t in tasks:
            data = t.model_dump(mode="json", include=EDITABLE_FIELDS)
            data["depends_on"] = [d for d in t.depends_on if d in exported]
            out.append({"id": t.id, **data})
        return {"version": 1, "exported_at": self.clock().isoformat(), "option_lists": option_lists, "tasks": out}

    # learning loop -----------------------------------------------------------------
    def insights(self) -> dict:
        tasks = [self.view(t) for t in self._tasks()]
        return compute_insights(tasks, self.store.events(None, limit=10**9), WEIGHTS)

    def schema(self) -> dict:
        return schema(self.option_lists_map())

    def meta(self) -> dict:
        tasks = self._tasks()
        people: Counter[str] = Counter()
        for t in tasks:
            people.update(t.waiting_on_me + t.waiting_for + t.stakeholders)
            if t.requested_by:
                people[t.requested_by] += 1
        opts = self.option_lists_map()
        return {
            "counts_by_status": dict(Counter(t.status.value for t in tasks)),
            "projects": sorted({t.project for t in tasks if t.project}),
            "areas_in_use": sorted({t.area.value for t in tasks if t.area}),
            "doable_in_in_use": sorted({v for t in tasks for v in t.doable_in}),
            "assignees": sorted({t.assignee for t in tasks}),
            "tags": [tag for tag, _ in Counter(tag for t in tasks for tag in t.tags).most_common()],
            "goals": sorted({g for t in tasks for g in t.goals}),
            "people": [p for p, _ in people.most_common()],
            "options": opts,
            "enums": enums(opts),
        }


def _preset(name: str, description: str, **config: Any) -> dict:
    return {
        "name": name,
        "description": description,
        "config": {"z": None, "color": None, "size": None, "scope": "open", **config},
    }


PRESET_VIEWS = [
    _preset(
        "Eisenhower",
        "Importance vs urgency (incl. due date). Top right: do now.",
        x="effective_urgency",
        y="importance",
        color="decision",
        size="score",
    ),
    _preset(
        "Value vs effort",
        "Top left = quick wins, bottom right = money pits.",
        x="effort",
        y="impact",
        color="project",
        size="importance",
    ),
    _preset(
        "Projects by urgency",
        "Which project is burning?",
        x="project",
        y="effective_urgency",
        color="area",
        size="importance",
    ),
    _preset(
        "Projects by importance",
        "Where the important work sits.",
        x="project",
        y="importance",
        color="decision",
        size="score",
    ),
    _preset(
        "Cost of skipping vs deadline",
        "Left = due soon; top = expensive to skip.",
        x="days_until_due",
        y="cost_of_inaction",
        color="area",
        size="score",
    ),
    _preset(
        "People waiting",
        "Who is blocked on me, and how important is it?",
        x="waiting_count",
        y="importance",
        color="project",
        size="effective_urgency",
    ),
    _preset(
        "Areas of life", "How work is spread over life areas.", x="area", y="score", color="decision", size="effort"
    ),
    _preset(
        "Where can I do it?",
        "Which tasks fit each setting (quiet focus, driving, at home…)?",
        x="doable_in",
        y="importance",
        color="decision",
        size="score",
    ),
    _preset(
        "3D: importance × urgency × effort",
        "Rotate to find important, urgent, cheap tasks.",
        x="effective_urgency",
        y="importance",
        z="effort",
        color="decision",
        size="score",
    ),
    _preset(
        "Hindsight: predicted vs real value",
        "Closed tasks: did importance predict value?",
        x="importance",
        y="hindsight_value",
        color="status",
        size="impact",
        scope="closed",
    ),
]


def dimensions() -> dict:
    return {
        "numeric": NUMERIC_DIMENSIONS,
        "categorical": CATEGORICAL_DIMENSIONS,
        "ratings_1_to_5": sorted(RATING_DIMENSIONS),
        "multi_value": sorted(MULTI_VALUE_DIMENSIONS),
    }


def _default_option_rows() -> dict[str, list[dict]]:
    return {
        dim: [{"key": k, "label": lbl, "position": i} for i, (k, lbl) in enumerate(items)]
        for dim, items in DEFAULT_OPTION_LISTS.items()
    }


def enums(option_lists: dict[str, list[dict]] | None = None) -> dict:
    opts = option_lists if option_lists is not None else _default_option_rows()
    out = {
        "status": [s.value for s in Status],
        "decision": [d.value for d in Decision],
        "energy": [e.value for e in Energy],
        "context": [c.value for c in Context],
        "area": [a.value for a in Area],
        "source.kind": [s.value for s in SourceKind],
    }
    for dim, rows in opts.items():
        out[dim] = [row["key"] for row in rows]
    return out


def schema(option_lists: dict[str, list[dict]] | None = None) -> dict:
    opts = option_lists if option_lists is not None else _default_option_rows()
    return {
        "task_fields": TaskFields.model_json_schema(),
        "enums": enums(opts),
        "option_lists": opts,
        "plot_dimensions": dimensions(),
        "score_weights": WEIGHTS,
        "workflow": [
            "1. CAPTURE: create (or upsert with a stable external_key) with status 'inbox'.",
            "2. ENRICH: fill as many dimensions as you can justify: due_date, importance, urgency, impact, effort, "
            "cost_of_inaction (+ _note), assignee, requested_by, waiting_on_me, project, area, doable_in, goals, "
            "helps_with, tags, source.",
            "3. JUDGE: decide do | schedule | delegate | drop, always with a rationale. Be willing to drop: "
            "this is a not-to-do list.",
            "4. SELECT: set_focus with an ordered list of what the human should do next, with a rationale.",
            "5. LEARN: after a task is done or dropped, ask the human how much it mattered and record "
            "hindsight_value (1-5), hindsight_note and, for dropped tasks, drop_regretted. Read insights to "
            "calibrate your judgement (what predicts value, where the human overrode agents).",
            "Every write needs an actor like 'claude-code@laptop'. Reads are free.",
        ],
    }
