from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import re
import sqlite3
import tempfile
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

from .config import Settings
from .schemas import (
    STAGE_ORDER,
    Artifact,
    BudgetInput,
    DeliverablesSnapshot,
    Event,
    Intervention,
    RunCreate,
    RunSettingsPatch,
    RunSnapshot,
    RunStatus,
    Source,
    StageApproval,
    StageDecision,
    StageReport,
    StageSnapshot,
    initial_stages,
    stage_index,
)
from .workflow import (
    LEGACY_WORKFLOW_VERSION,
    STAGE_KEYS,
    WORKFLOW_VERSION,
    WorkflowConflict,
    downstream,
    feedback_restart,
    following,
    initial_workflow_stages,
)


def utc_now() -> datetime:
    return datetime.now(UTC)


def _json(value: Any) -> str:
    if hasattr(value, "model_dump"):
        value = value.model_dump(mode="json")
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def _unjson(value: str | None, default: Any) -> Any:
    if not value:
        return default
    return json.loads(value)


def _redact(value: Any, *, max_string_chars: int | None = None) -> Any:
    if isinstance(value, dict):
        return {
            str(key): _redact(item, max_string_chars=max_string_chars)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_redact(item, max_string_chars=max_string_chars) for item in value]
    if isinstance(value, str):
        value = re.sub(
            r"(?i)(api[_-]?key|authorization|secret|password)(\s*[:=]\s*)[^\s,;]+",
            r"\1\2[redacted]",
            value,
        )
        value = re.sub(r"\bsk-[A-Za-z0-9_-]{12,}\b", "[redacted]", value)
        if max_string_chars is not None:
            return value[:max_string_chars]
        return value
    return value


class SQLiteStore:
    """SQLite source of truth for run state, revisions, events and artifact metadata."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.data_dir = settings.data_dir.resolve()
        self.runs_dir = self.data_dir / "runs"
        self.uploads_dir = self.data_dir / "uploads"
        self.database = self.data_dir / "researchpilot.sqlite3"
        self._lock = threading.RLock()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self.uploads_dir.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.database, timeout=15, check_same_thread=False)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=15000")
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        if self.database.exists():
            with sqlite3.connect(self.database) as source:
                columns = {row[1] for row in source.execute("PRAGMA table_info(runs)")}
                if columns and "workflow_version" not in columns:
                    backup_path = self.data_dir / "researchpilot.pre-v2.sqlite3.backup"
                    if not backup_path.exists():
                        with sqlite3.connect(backup_path) as backup:
                            source.backup(backup)
        with self._lock, self._connection() as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY,
                    topic TEXT NOT NULL,
                    status TEXT NOT NULL,
                    current_stage TEXT,
                    active_revision INTEGER NOT NULL,
                    mode TEXT NOT NULL,
                    language TEXT NOT NULL,
                    dataset TEXT NOT NULL,
                    requested_model TEXT NOT NULL,
                    actual_models_json TEXT NOT NULL,
                    budgets_json TEXT NOT NULL,
                    usage_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    last_event_seq INTEGER NOT NULL DEFAULT 0,
                    error_json TEXT,
                    state_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS revisions (
                    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
                    revision INTEGER NOT NULL,
                    parent_revision INTEGER,
                    instruction TEXT,
                    restart_from TEXT,
                    created_at TEXT NOT NULL,
                    status TEXT NOT NULL,
                    PRIMARY KEY (run_id, revision)
                );
                CREATE TABLE IF NOT EXISTS events (
                    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
                    seq INTEGER NOT NULL,
                    revision_id TEXT NOT NULL,
                    attempt_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    stage TEXT,
                    payload_json TEXT NOT NULL,
                    PRIMARY KEY (run_id, seq)
                );
                CREATE INDEX IF NOT EXISTS events_run_time ON events(run_id, seq);
                CREATE TABLE IF NOT EXISTS artifacts (
                    id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
                    revision_id INTEGER NOT NULL,
                    stage TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    name TEXT NOT NULL,
                    relative_path TEXT NOT NULL,
                    sha256 TEXT NOT NULL,
                    state TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS artifacts_run ON artifacts(run_id, created_at);
                CREATE TABLE IF NOT EXISTS interventions (
                    id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
                    revision_id INTEGER NOT NULL,
                    instruction TEXT NOT NULL,
                    restart_from TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    effective_at TEXT
                );
                CREATE TABLE IF NOT EXISTS uploads (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    relative_path TEXT NOT NULL,
                    rows INTEGER NOT NULL,
                    columns_json TEXT NOT NULL,
                    target_column TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )

            additions = {
                "runs": {
                    "workflow_version": "TEXT NOT NULL DEFAULT 'legacy-8-v1'",
                    "state_version": "INTEGER NOT NULL DEFAULT 0",
                    "settings_version": "INTEGER NOT NULL DEFAULT 0",
                    "review_stages_json": "TEXT NOT NULL DEFAULT '[]'",
                    "control_intent": "TEXT",
                    "parent_run_id": "TEXT",
                },
                "artifacts": {
                    "logical_role": "TEXT",
                    "visibility": "TEXT NOT NULL DEFAULT 'process'",
                    "execution_id": "TEXT",
                    "media_type": "TEXT",
                },
            }
            for table, columns in additions.items():
                present = {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}
                for column, declaration in columns.items():
                    if column not in present:
                        connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declaration}")
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS stage_executions (
                    id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id),
                    revision INTEGER NOT NULL, stage TEXT NOT NULL, status TEXT NOT NULL,
                    workspace TEXT NOT NULL, input_json TEXT NOT NULL,
                    result_json TEXT, report_json TEXT, created_at TEXT NOT NULL, finished_at TEXT
                );
                CREATE INDEX IF NOT EXISTS executions_run ON stage_executions(run_id,created_at);
                CREATE TABLE IF NOT EXISTS stage_approvals (
                    id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id),
                    stage TEXT NOT NULL, execution_id TEXT NOT NULL, revision INTEGER NOT NULL,
                    status TEXT NOT NULL, approval_json TEXT NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS one_pending_gate
                    ON stage_approvals(run_id) WHERE status='pending';
                CREATE TABLE IF NOT EXISTS workflow_commands (
                    id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id),
                    idempotency_key TEXT NOT NULL, request_json TEXT NOT NULL,
                    created_at TEXT NOT NULL, UNIQUE(run_id,idempotency_key)
                );
                CREATE TABLE IF NOT EXISTS publications (
                    id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id),
                    revision INTEGER NOT NULL, execution_id TEXT NOT NULL,
                    status TEXT NOT NULL, candidate_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS model_calls (
                    request_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id),
                    revision INTEGER NOT NULL, attempt_id TEXT NOT NULL, stage TEXT NOT NULL,
                    model TEXT NOT NULL, reserved_tokens INTEGER NOT NULL, tokens INTEGER,
                    finished INTEGER NOT NULL DEFAULT 0
                );
                PRAGMA user_version=2;
            """)
            execution_columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(stage_executions)")
            }
            if "context_json" not in execution_columns:
                connection.execute(
                    "ALTER TABLE stage_executions ADD COLUMN "
                    "context_json TEXT NOT NULL DEFAULT '{}'"
                )

    def create_run(
        self,
        request: RunCreate,
        requested_model: str,
        *,
        workflow_version: str = WORKFLOW_VERSION,
        parent_run_id: str | None = None,
    ) -> RunSnapshot:
        run_id = uuid.uuid4().hex
        now = utc_now().isoformat()
        state = {
            "brief": None,
            "plan": None,
            "sources": [],
            "experiments": None,
            "analysis": None,
            "paper_markdown": None,
            "review": None,
            "stages": initial_workflow_stages()
            if workflow_version == WORKFLOW_VERSION
            else initial_stages(),
            "next_stage": STAGE_KEYS[0] if workflow_version == WORKFLOW_VERSION else None,
            "publication_id": None,
            "loop_counts": {},
            "routing_feedback": [],
            "interventions": [],
        }
        with self._lock, self._connection() as connection:
            connection.execute(
                """INSERT INTO runs
                   (id,topic,status,current_stage,active_revision,mode,language,dataset,
                    requested_model,actual_models_json,budgets_json,usage_json,created_at,
                    updated_at,last_event_seq,error_json,state_json,workflow_version,parent_run_id,
                    review_stages_json)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    run_id,
                    request.topic,
                    RunStatus.QUEUED.value,
                    None,
                    1,
                    request.mode,
                    request.language,
                    request.dataset,
                    requested_model,
                    "[]",
                    _json(request.budgets),
                    _json({"calls": 0, "tokens": 0, "cpu_seconds": 0}),
                    now,
                    now,
                    0,
                    None,
                    _json(state),
                    workflow_version,
                    parent_run_id,
                    _json(request.review_stages if workflow_version == WORKFLOW_VERSION else []),
                ),
            )
            connection.execute(
                "INSERT INTO revisions(run_id,revision,parent_revision,created_at,status) "
                "VALUES(?,?,?,?,?)",
                (run_id, 1, None, now, "active"),
            )
        self.run_root(run_id).mkdir(parents=True, exist_ok=True)
        return self.get_snapshot(run_id)

    def run_root(self, run_id: str) -> Path:
        if not re.fullmatch(r"[a-f0-9]{32}", run_id):
            raise ValueError("invalid run id")
        return self.runs_dir / run_id

    def get_row(self, run_id: str) -> sqlite3.Row | None:
        with self._connection() as connection:
            return connection.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()

    def get_run_state(self, run_id: str) -> dict[str, Any]:
        row = self.get_row(run_id)
        if row is None:
            raise KeyError(run_id)
        return _unjson(row["state_json"], {})

    def list_run_rows(self, limit: int = 100) -> list[sqlite3.Row]:
        with self._connection() as connection:
            return list(
                connection.execute(
                    "SELECT * FROM runs ORDER BY created_at DESC LIMIT ?", (limit,)
                ).fetchall()
            )

    def update_run(self, run_id: str, **fields: Any) -> None:
        allowed = {
            "status",
            "current_stage",
            "active_revision",
            "actual_models_json",
            "budgets_json",
            "usage_json",
            "error_json",
        }
        aliases = {"actual_models", "budgets", "usage", "error"}
        if not fields or set(fields) - (allowed | aliases):
            raise ValueError("unsupported or empty run update")
        values = dict(fields)
        if "status" in values and isinstance(values["status"], RunStatus):
            values["status"] = values["status"].value
        if "actual_models" in values:
            values["actual_models_json"] = _json(values.pop("actual_models"))
        if "budgets" in values:
            values["budgets_json"] = _json(values.pop("budgets"))
        if "usage" in values:
            values["usage_json"] = _json(values.pop("usage"))
        if "error" in values:
            item = values.pop("error")
            values["error_json"] = _json(item) if item is not None else None
        assignments = ",".join(f"{name}=?" for name in values)
        params = [*values.values(), utc_now().isoformat(), run_id]
        with self._lock, self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if values.get("status") == "completed":
                existing = connection.execute(
                    "SELECT workflow_version FROM runs WHERE id=?", (run_id,)
                ).fetchone()
                if existing and existing[0] == WORKFLOW_VERSION:
                    raise WorkflowConflict(
                        "publication_required",
                        "Use the atomic publication transition to complete a research run.",
                    )
            cursor = connection.execute(
                f"UPDATE runs SET "
                f"{assignments},state_version=state_version+1,updated_at=? WHERE id=?",
                params,
            )
            if cursor.rowcount != 1:
                raise KeyError(run_id)

    def update_settings(
        self, run_id: str, patch: RunSettingsPatch, *, active: bool = False
    ) -> None:
        """Serialize user settings against usage, reservations and stage boundaries."""
        with self._lock, self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = self._workflow_row(connection, run_id)
            if row["status"] in {"completed", "cancelled"} or row["control_intent"] == "cancel":
                raise WorkflowConflict(
                    "invalid_transition", "Completed or cancelled runs cannot change settings."
                )
            if row["settings_version"] != patch.expected_settings_version:
                raise WorkflowConflict(
                    "settings_conflict", "Settings changed. Refresh and review before saving again."
                )
            previous = {
                "mode": row["mode"],
                "review_stages": _unjson(row["review_stages_json"], []),
                "budgets": BudgetInput.model_validate_json(row["budgets_json"]).model_dump(),
            }
            changes = patch.model_dump(exclude_unset=True, exclude={"expected_settings_version"})
            updated = {**previous, **changes}
            updated["budgets"] = {**previous["budgets"], **changes.get("budgets", {})}
            if previous == updated:
                return
            if "budgets" in changes:
                usage = _unjson(row["usage_json"], {})
                held = connection.execute(
                    "SELECT COALESCE(SUM(reserved_tokens),0) FROM model_calls "
                    "WHERE run_id=? AND tokens IS NULL",
                    (run_id,),
                ).fetchone()[0]
                lowered = any(
                    value < previous["budgets"][name] for name, value in changes["budgets"].items()
                )
                if lowered:
                    execution_live = connection.execute(
                        "SELECT 1 FROM stage_executions WHERE run_id=? "
                        "AND status='running' LIMIT 1",
                        (run_id,),
                    ).fetchone()
                    request_live = connection.execute(
                        "SELECT 1 FROM model_calls WHERE run_id=? AND finished=0 LIMIT 1",
                        (run_id,),
                    ).fetchone()
                    if (
                        row["status"] in {"running", "pausing"}
                        or active
                        or execution_live
                        or request_live
                    ):
                        raise WorkflowConflict(
                            "budget_reduction_requires_pause",
                            "Pause the run and wait for active work to finish "
                            "before lowering limits.",
                        )
                for name, consumed in (
                    ("max_calls", usage.get("calls", 0)),
                    ("max_tokens", usage.get("tokens", 0) + held),
                    ("cpu_seconds", usage.get("cpu_seconds", 0)),
                ):
                    if name in changes["budgets"] and updated["budgets"][name] < consumed:
                        raise WorkflowConflict(
                            "budget_below_usage",
                            f"{name} must cover at least {consumed} consumed or reserved units.",
                        )
            connection.execute(
                "UPDATE runs SET mode=?,review_stages_json=?,budgets_json=?,"
                "settings_version=settings_version+1 WHERE id=?",
                (
                    updated["mode"],
                    _json(updated["review_stages"]),
                    _json(updated["budgets"]),
                    run_id,
                ),
            )
            self._event_tx(
                connection,
                row,
                "run_settings_updated",
                {
                    "previous": previous,
                    "current": updated,
                    "settings_version": row["settings_version"] + 1,
                },
            )

    def increase_token_budget(self, run_id: str, max_tokens: int) -> int:
        """Raise a paused/terminal run's token ceiling with an atomic audit event."""
        allowed_statuses = {"paused", "failed", "completed"}
        with self._lock, self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT status,active_revision,budgets_json FROM runs WHERE id=?",
                (run_id,),
            ).fetchone()
            if row is None:
                raise KeyError(run_id)
            if row["status"] not in allowed_statuses:
                raise ValueError("run status does not allow a budget increase")
            budgets = BudgetInput.model_validate_json(row["budgets_json"]).model_dump()
            previous_max_tokens = int(budgets.get("max_tokens", 0))
            if max_tokens <= previous_max_tokens:
                raise ValueError("new token budget must exceed the current maximum")
            budgets["max_tokens"] = max_tokens
            timestamp = utc_now()
            seq = connection.execute(
                "SELECT COALESCE(MAX(seq),0)+1 FROM events WHERE run_id=?", (run_id,)
            ).fetchone()[0]
            revision = int(row["active_revision"])
            payload = _redact(
                {
                    "previous_max_tokens": previous_max_tokens,
                    "new_max_tokens": max_tokens,
                },
                max_string_chars=self.settings.max_event_payload_chars,
            )
            connection.execute(
                """INSERT INTO events
                   (run_id,seq,revision_id,attempt_id,kind,timestamp,stage,payload_json)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (
                    run_id,
                    seq,
                    f"{run_id}:r{revision}",
                    "system",
                    "token_budget_increased",
                    timestamp.isoformat(),
                    None,
                    _json(payload),
                ),
            )
            connection.execute(
                "UPDATE runs SET budgets_json=?,last_event_seq=?,"
                "state_version=state_version+1,settings_version=settings_version+1,"
                "updated_at=? WHERE id=?",
                (_json(budgets), seq, timestamp.isoformat(), run_id),
            )
        return previous_max_tokens

    def update_state(self, run_id: str, **updates: Any) -> dict[str, Any]:
        with self._lock, self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT state_json FROM runs WHERE id=?", (run_id,)).fetchone()
            if row is None:
                raise KeyError(run_id)
            state = _unjson(row["state_json"], {})
            state.update(_redact(updates))
            connection.execute(
                "UPDATE runs SET "
                "state_json=?,state_version=state_version+1,updated_at=? WHERE id=?",
                (_json(state), utc_now().isoformat(), run_id),
            )
            return state

    def update_stage(self, run_id: str, stage: str, status: str, detail: str | None = None) -> None:
        stage_index(stage)
        with self._lock, self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT state_json FROM runs WHERE id=?", (run_id,)).fetchone()
            if row is None:
                raise KeyError(run_id)
            state = _unjson(row["state_json"], {})
            for current in state.get("stages", []):
                if current["key"] == stage:
                    current["status"] = status
                    current["detail"] = detail[:500] if detail else None
                    break
            connection.execute(
                "UPDATE runs SET state_json=?,current_stage=?,updated_at=? WHERE id=?",
                (_json(state), stage, utc_now().isoformat(), run_id),
            )

    def add_event(
        self,
        run_id: str,
        kind: str,
        payload: dict[str, Any] | None = None,
        *,
        stage: str | None = None,
        revision: int | None = None,
        attempt_id: str | None = None,
    ) -> Event:
        with self._lock, self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT active_revision FROM runs WHERE id=?", (run_id,)
            ).fetchone()
            if row is None:
                raise KeyError(run_id)
            seq = connection.execute(
                "SELECT COALESCE(MAX(seq),0)+1 FROM events WHERE run_id=?", (run_id,)
            ).fetchone()[0]
            revision_number = revision if revision is not None else row["active_revision"]
            timestamp = utc_now()
            clean_payload = _redact(
                payload or {}, max_string_chars=self.settings.max_event_payload_chars
            )
            connection.execute(
                """INSERT INTO events
                   (run_id,seq,revision_id,attempt_id,kind,timestamp,stage,payload_json)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (
                    run_id,
                    seq,
                    f"{run_id}:r{revision_number}",
                    attempt_id or "system",
                    kind,
                    timestamp.isoformat(),
                    stage,
                    _json(clean_payload),
                ),
            )
            connection.execute(
                "UPDATE runs SET "
                "last_event_seq=?,state_version=state_version+1,updated_at=? WHERE "
                "id=?",
                (seq, timestamp.isoformat(), run_id),
            )
        return Event(
            run_id=run_id,
            revision_id=f"{run_id}:r{revision_number}",
            attempt_id=attempt_id or "system",
            seq=seq,
            kind=kind,
            timestamp=timestamp,
            stage=stage,
            payload=clean_payload,
        )

    def events_after(self, run_id: str, after: int = 0, limit: int = 500) -> list[Event]:
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT * FROM events WHERE run_id=? AND seq>? ORDER BY seq LIMIT ?",
                (run_id, max(0, after), min(max(limit, 1), 2000)),
            ).fetchall()
        return [self._event_from_row(row) for row in rows]

    @staticmethod
    def _event_from_row(row: sqlite3.Row) -> Event:
        return Event(
            run_id=row["run_id"],
            revision_id=row["revision_id"],
            attempt_id=row["attempt_id"],
            seq=row["seq"],
            kind=row["kind"],
            timestamp=datetime.fromisoformat(row["timestamp"]),
            stage=row["stage"],
            payload=_unjson(row["payload_json"], {}),
        )

    def create_intervention(self, run_id: str, instruction: str, restart_from: str) -> Intervention:
        first_stage = stage_index(restart_from)
        now = utc_now()
        intervention = Intervention(
            id=uuid.uuid4().hex,
            instruction=instruction,
            revision_id=0,
            restart_from=restart_from,
            created_at=now,
        )
        with self._lock, self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT active_revision,state_json FROM runs WHERE id=?", (run_id,)
            ).fetchone()
            if row is None:
                raise KeyError(run_id)
            revision = int(row["active_revision"]) + 1
            intervention = intervention.model_copy(update={"revision_id": revision})
            state = _unjson(row["state_json"], {})
            state.setdefault("interventions", []).append(intervention.model_dump(mode="json"))
            connection.execute(
                "INSERT INTO revisions(run_id,revision,parent_revision,instruction,"
                "restart_from,created_at,status) "
                "VALUES(?,?,?,?,?,?,?)",
                (
                    run_id,
                    revision,
                    row["active_revision"],
                    instruction,
                    restart_from,
                    now.isoformat(),
                    "active",
                ),
            )
            connection.execute(
                "INSERT INTO interventions(id,run_id,revision_id,instruction,"
                "restart_from,created_at) "
                "VALUES(?,?,?,?,?,?)",
                (
                    intervention.id,
                    run_id,
                    revision,
                    instruction,
                    restart_from,
                    now.isoformat(),
                ),
            )
            stages = state.get("stages", [])
            invalidated = {key for key in STAGE_ORDER if stage_index(key) >= first_stage}
            payload_slots = {
                "literature": (
                    "sources",
                    "plan",
                    "experiments",
                    "analysis",
                    "paper_markdown",
                    "review",
                ),
                "plan": ("plan", "experiments", "analysis", "paper_markdown", "review"),
                "writing": ("paper_markdown", "review"),
            }
            for slot in payload_slots.get(restart_from, ()):
                state[slot] = [] if slot == "sources" else None
            for stage in stages:
                if stage["key"] in invalidated:
                    stage["status"] = "stale"
            artifact_rows = connection.execute(
                "SELECT id,stage FROM artifacts WHERE run_id=? AND state='valid'", (run_id,)
            ).fetchall()
            for artifact in artifact_rows:
                if artifact["stage"] in invalidated:
                    connection.execute(
                        "UPDATE artifacts SET state='stale' WHERE id=?", (artifact["id"],)
                    )
            connection.execute(
                "UPDATE runs SET active_revision=?,state_json=?,updated_at=? WHERE id=?",
                (revision, _json(state), now.isoformat(), run_id),
            )
        return intervention

    def record_human_response(
        self, run_id: str, instruction: str, effective_at: str
    ) -> Intervention:
        """Persist a guided checkpoint response without creating a new plan revision."""
        if not instruction.strip() or len(instruction) > 2_000:
            raise ValueError("human response must contain 1 to 2000 characters")
        now = utc_now()
        with self._lock, self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT active_revision,state_json FROM runs WHERE id=?", (run_id,)
            ).fetchone()
            if row is None:
                raise KeyError(run_id)
            intervention = Intervention(
                id=uuid.uuid4().hex,
                instruction=instruction.strip(),
                revision_id=row["active_revision"],
                restart_from="human_response",
                created_at=now,
                effective_at=effective_at,
            )
            state = _unjson(row["state_json"], {})
            state.setdefault("interventions", []).append(intervention.model_dump(mode="json"))
            connection.execute(
                "INSERT INTO interventions(id,run_id,revision_id,instruction,"
                "restart_from,created_at,effective_at) "
                "VALUES(?,?,?,?,?,?,?)",
                (
                    intervention.id,
                    run_id,
                    intervention.revision_id,
                    intervention.instruction,
                    intervention.restart_from,
                    now.isoformat(),
                    effective_at,
                ),
            )
            connection.execute(
                "UPDATE runs SET "
                "state_json=?,state_version=state_version+1,updated_at=? WHERE id=?",
                (_json(_redact(state)), now.isoformat(), run_id),
            )
        return intervention

    def set_intervention_effective(self, intervention_id: str, stage: str) -> None:
        with self._lock, self._connection() as connection:
            connection.execute(
                "UPDATE interventions SET effective_at=? WHERE id=?",
                (stage, intervention_id),
            )
            rows = connection.execute(
                "SELECT id AS run_id,state_json FROM runs "
                "WHERE id=(SELECT run_id FROM interventions WHERE id=?)",
                (intervention_id,),
            ).fetchone()
            if rows:
                state = _unjson(rows["state_json"], {})
                for record in state.get("interventions", []):
                    if record.get("id") == intervention_id:
                        record["effective_at"] = stage
                        break
                connection.execute(
                    "UPDATE runs SET "
                    "state_json=?,state_version=state_version+1,updated_at=? WHERE "
                    "id=?",
                    (_json(state), utc_now().isoformat(), rows["run_id"]),
                )

    def register_artifact(
        self,
        run_id: str,
        revision_id: int,
        stage: str,
        kind: str,
        path: Path,
        *,
        name: str | None = None,
        state: str = "valid",
    ) -> Artifact:
        root = self.run_root(run_id).resolve()
        resolved = path.resolve()
        try:
            relative = resolved.relative_to(root)
        except ValueError as exc:
            raise ValueError("artifact must be stored under its run directory") from exc
        if not resolved.is_file():
            raise FileNotFoundError(resolved)
        digest = hashlib.sha256(resolved.read_bytes()).hexdigest()
        artifact_id = uuid.uuid4().hex
        now = utc_now()
        artifact = Artifact(
            id=artifact_id,
            run_id=run_id,
            revision_id=revision_id,
            stage=stage,
            kind=kind,
            name=name or resolved.name,
            relative_path=PurePosixPath(*relative.parts).as_posix(),
            sha256=digest,
            state=state,  # type: ignore[arg-type]
            created_at=now,
            download_url=f"/api/artifacts/{artifact_id}",
        )
        with self._lock, self._connection() as connection:
            connection.execute(
                """INSERT INTO artifacts
                   (id,run_id,revision_id,stage,kind,name,relative_path,sha256,state,created_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (
                    artifact.id,
                    artifact.run_id,
                    artifact.revision_id,
                    artifact.stage,
                    artifact.kind,
                    artifact.name,
                    artifact.relative_path,
                    artifact.sha256,
                    artifact.state,
                    now.isoformat(),
                ),
            )
        return artifact

    def write_artifact(
        self,
        run_id: str,
        revision_id: int,
        stage: str,
        kind: str,
        relative_path: str,
        content: bytes | str,
        *,
        name: str | None = None,
    ) -> Artifact:
        root = self.run_root(run_id).resolve()
        candidate = (root / relative_path).resolve()
        try:
            candidate.relative_to(root)
        except ValueError as exc:
            raise ValueError("artifact path escapes its run directory") from exc
        candidate.parent.mkdir(parents=True, exist_ok=True)
        payload = content.encode("utf-8") if isinstance(content, str) else content
        descriptor, temporary = tempfile.mkstemp(prefix=".artifact-", dir=candidate.parent)
        try:
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, candidate)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        return self.register_artifact(run_id, revision_id, stage, kind, candidate, name=name)

    def list_artifacts(self, run_id: str) -> list[Artifact]:
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT * FROM artifacts WHERE run_id=? ORDER BY created_at, id", (run_id,)
            ).fetchall()
        return [self._artifact_from_row(row) for row in rows]

    def get_artifact(self, artifact_id: str) -> Artifact | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM artifacts WHERE id=?", (artifact_id,)
            ).fetchone()
        return self._artifact_from_row(row) if row else None

    def artifact_path(self, artifact: Artifact) -> Path:
        root = self.run_root(artifact.run_id).resolve()
        path = (root / artifact.relative_path).resolve()
        try:
            path.relative_to(root)
        except ValueError as exc:
            raise ValueError("stored artifact path escapes its run directory") from exc
        return path

    @staticmethod
    def _artifact_from_row(row: sqlite3.Row) -> Artifact:
        return Artifact(
            id=row["id"],
            run_id=row["run_id"],
            revision_id=row["revision_id"],
            stage=row["stage"],
            kind=row["kind"],
            name=row["name"],
            relative_path=row["relative_path"],
            sha256=row["sha256"],
            state=row["state"],
            created_at=datetime.fromisoformat(row["created_at"]),
            download_url=f"/api/artifacts/{row['id']}",
            logical_role=row["logical_role"],
            visibility=row["visibility"],
            execution_id=row["execution_id"],
            media_type=row["media_type"],
            preview_url=f"/api/artifacts/{row['id']}?inline=true"
            if row["media_type"] == "application/pdf" or row["name"].lower().endswith(".pdf")
            else None,
        )

    def save_upload(
        self,
        name: str,
        content: bytes,
        rows: int,
        columns: list[str],
        target_column: str,
    ) -> dict[str, Any]:
        upload_id = uuid.uuid4().hex
        safe_name = Path(name).name[:160] or "dataset.csv"
        relative_path = f"{upload_id}.csv"
        destination = self.uploads_dir / relative_path
        descriptor, temporary = tempfile.mkstemp(prefix=".upload-", dir=self.uploads_dir)
        try:
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, destination)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        now = utc_now()
        with self._lock, self._connection() as connection:
            connection.execute(
                "INSERT INTO uploads(id,name,relative_path,rows,columns_json,"
                "target_column,created_at) "
                "VALUES(?,?,?,?,?,?,?)",
                (
                    upload_id,
                    safe_name,
                    relative_path,
                    rows,
                    _json(columns),
                    target_column,
                    now.isoformat(),
                ),
            )
        return {
            "id": upload_id,
            "name": safe_name,
            "rows": rows,
            "columns": columns,
            "target_column": target_column,
        }

    def get_upload(self, upload_id: str) -> dict[str, Any] | None:
        if not re.fullmatch(r"[a-f0-9]{32}", upload_id):
            return None
        with self._connection() as connection:
            row = connection.execute("SELECT * FROM uploads WHERE id=?", (upload_id,)).fetchone()
        if row is None:
            return None
        path = (self.uploads_dir / row["relative_path"]).resolve()
        try:
            path.relative_to(self.uploads_dir.resolve())
        except ValueError:
            return None
        return {
            "id": row["id"],
            "name": row["name"],
            "path": path,
            "rows": row["rows"],
            "columns": _unjson(row["columns_json"], []),
            "target_column": row["target_column"],
        }

    def get_snapshot(self, run_id: str) -> RunSnapshot:
        # All projections share one SQLite read snapshot, even with independent writers.
        with self._connection() as connection:
            connection.execute("BEGIN")
            row = connection.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
            if row is None:
                raise KeyError(run_id)
            state = _unjson(row["state_json"], {})
            artifacts = [
                self._artifact_from_row(item)
                for item in connection.execute(
                    "SELECT * FROM artifacts WHERE run_id=? ORDER BY created_at,id", (run_id,)
                )
            ]
            events = [
                self._event_from_row(item)
                for item in connection.execute(
                    "SELECT * FROM events WHERE run_id=? AND seq>? ORDER BY seq",
                    (run_id, max(0, row["last_event_seq"] - 100)),
                )
            ]
            gate_row = connection.execute(
                "SELECT approval_json FROM stage_approvals WHERE run_id=? AND status='pending'",
                (run_id,),
            ).fetchone()
            gate = StageApproval.model_validate_json(gate_row[0]) if gate_row else None
            deliverables = self._deliverables(connection, row, state, artifacts)
            stages = [StageSnapshot.model_validate(item) for item in state.get("stages", [])]
            for stage in stages:
                if row["workflow_version"] == WORKFLOW_VERSION:
                    stage.feedback_restart = feedback_restart(stage.key)
                stage.allowed_actions = (
                    ["approve", "revise"]
                    if (gate and gate.stage == stage.key and row["status"] == "waiting_for_user")
                    else []
                )
            status = row["status"]
            if row["workflow_version"] == LEGACY_WORKFLOW_VERSION:
                actions = ["clone", "download_history"]
            elif status == "waiting_for_user":
                actions = ["approve", "revise", "pause", "cancel"]
            elif status in {"paused", "failed"}:
                actions = ["resume", "cancel", "intervene", "clone"]
            elif status == "completed":
                actions = ["download", "intervene", "clone"]
            elif status == "cancelled":
                actions = ["clone"]
            else:
                actions = ["pause", "cancel", "intervene"]
            return RunSnapshot(
                id=row["id"],
                topic=row["topic"],
                status=status,
                current_stage=row["current_stage"],
                active_revision=row["active_revision"],
                mode=row["mode"],
                review_stages=_unjson(row["review_stages_json"], []),
                settings_version=row["settings_version"],
                language=row["language"],
                dataset=row["dataset"],
                workflow_version=row["workflow_version"],
                state_version=row["state_version"],
                parent_run_id=row["parent_run_id"],
                pending_approval=gate,
                available_actions=actions,
                deliverables=deliverables,
                requested_model=row["requested_model"],
                actual_models=_unjson(row["actual_models_json"], []),
                created_at=row["created_at"],
                updated_at=row["updated_at"],
                budgets=BudgetInput.model_validate(_unjson(row["budgets_json"], {})),
                usage=_unjson(row["usage_json"], {}),
                last_event_seq=row["last_event_seq"],
                error=_unjson(row["error_json"], None),
                stages=stages,
                brief=state.get("brief"),
                plan=state.get("plan"),
                sources=[Source.model_validate(item) for item in state.get("sources", [])],
                experiments=state.get("experiments"),
                analysis=state.get("analysis"),
                paper_markdown=state.get("paper_markdown"),
                review=state.get("review"),
                artifacts=artifacts,
                interventions=state.get("interventions", []),
                events=events,
            )

    def list_snapshots(self, limit: int = 100) -> list[RunSnapshot]:
        return [self.get_snapshot(row["id"]) for row in self.list_run_rows(limit)]

    def recover_incomplete(self) -> list[str]:
        recovered = []
        with self._lock, self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            rows = connection.execute(
                "SELECT * FROM runs WHERE status IN ('running','pausing','waiting_for_user') "
                "AND NOT (workflow_version=? AND status='waiting_for_user')",
                (WORKFLOW_VERSION,),
            ).fetchall()
            for row in rows:
                run_id = row["id"]
                state = _unjson(row["state_json"], {})
                for stage in state.get("stages", []):
                    if stage["status"] == "running":
                        stage["status"] = "pending"
                error = {
                    "code": "interrupted",
                    "message": (
                        "The server restarted during this run. Resume explicitly to continue."
                    ),
                    "recoverable": True,
                }
                self._save_workflow(
                    connection,
                    row,
                    state,
                    status="paused",
                    current_stage=row["current_stage"],
                    error=error,
                )
                connection.execute(
                    "UPDATE stage_executions SET status='interrupted' "
                    "WHERE run_id=? AND status='running'",
                    (run_id,),
                )
                connection.execute(
                    "UPDATE model_calls SET finished=1 WHERE run_id=? AND finished=0", (run_id,)
                )
                self._event_tx(connection, row, "run_interrupted", error)
                recovered.append(run_id)
            # Startup owns no live workers. A revision or cancellation may already
            # have changed the run status before its previous worker was interrupted.
            connection.execute(
                "UPDATE stage_executions SET status='interrupted',finished_at=? "
                "WHERE status='running'",
                (utc_now().isoformat(),),
            )
            connection.execute("UPDATE model_calls SET finished=1 WHERE finished=0")
        return recovered

    def release_execution(self, run_id: str, execution_id: str | None) -> None:
        """Release an attempt only after its owning worker has actually returned."""
        if execution_id is None:
            return
        with self._lock, self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                "UPDATE stage_executions SET status='interrupted',finished_at=? "
                "WHERE run_id=? AND id=? AND status='running'",
                (utc_now().isoformat(), run_id, execution_id),
            )
            self._checkpoint_paused_refinement_tx(connection, run_id, execution_id)

    def checkpoint_paused_refinement(self, run_id: str, execution_id: str) -> str | None:
        """Capture source from a quiescent pause, including pauses by an older service.

        The caller must have reaped the owning worker before invoking this method.
        Normal runtime calls it through release_execution after adapter cleanup.
        This registers source history only; it never changes a stage result.
        """
        with self._lock, self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            return self._checkpoint_paused_refinement_tx(connection, run_id, execution_id)

    def _checkpoint_paused_refinement_tx(self, connection, run_id, execution_id):
        row = connection.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        if not row or row["status"] != "paused" or row["current_stage"] != "iterative_refine":
            return None
        previous = self._refinement_source_attempt_tx(connection, row)
        if (
            not previous or previous["id"] != execution_id
            or previous["revision"] != row["active_revision"]
            or previous["status"] != "interrupted" or not previous["finished_at"]
            or connection.execute(
                "SELECT 1 FROM stage_executions WHERE run_id=? AND status='running'", (run_id,),
            ).fetchone()
            or connection.execute(
                "SELECT 1 FROM model_calls WHERE run_id=? AND attempt_id=? AND finished=0",
                (run_id, execution_id),
            ).fetchone()
        ):
            return None
        workspace = self.run_root(run_id).resolve() / "attempts" / execution_id
        source = workspace / "stage-13/port-receipts.jsonl"
        if (
            Path(previous["workspace"]) != workspace
            or source.is_symlink() or any(parent.is_symlink() for parent in source.parents)
            or not source.is_file()
        ):
            return None
        try:
            receipts = [
                json.loads(line) for line in source.read_text().splitlines() if line.strip()
            ]
        except (OSError, ValueError):
            return None
        if not receipts or any(not isinstance(item, dict) for item in receipts):
            return None
        if not any(item.get("operation") == "model" for item in receipts):
            retry = self._refinement_workspace_retry(previous, workspace, receipts)
            if retry is None:
                return None
            diagnostic = self._register_output_tx(connection, row, previous, {
                "path": str(source), "kind": "execution_diagnostic",
                "logical_role": "recovery:refinement_workspace_failure",
            })
            connection.execute("UPDATE artifacts SET state='stale' WHERE id=?", (diagnostic.id,))
            source = retry[0]
        for project in (workspace / "stage-13").glob("experiment_v*"):
            if not project.name.removeprefix("experiment_v").isdigit() or project.is_symlink():
                continue
            for path in project.rglob("*.py"):
                if path.is_symlink() or any(parent.is_symlink() for parent in path.parents):
                    continue
                saved = self._register_output_tx(connection, row, previous, {
                    "path": str(path), "kind": "source_checkpoint",
                    "logical_role": "recovery:refinement_draft",
                })
                connection.execute("UPDATE artifacts SET state='stale' WHERE id=?", (saved.id,))
        inherited = workspace / "stage-13/recovered-response.jsonl"
        if inherited != source and inherited.is_file() and not inherited.is_symlink():
            saved = self._register_output_tx(connection, row, previous, {
                "path": str(inherited), "kind": "source_checkpoint",
                "logical_role": "recovery:refinement_prior_source",
            })
            connection.execute("UPDATE artifacts SET state='stale' WHERE id=?", (saved.id,))
        artifact = self._register_output_tx(connection, row, previous, {
            "path": str(source), "kind": "source_checkpoint",
            "logical_role": "recovery:refinement_source",
        })
        if artifact.state == "stale":
            return artifact.id
        # Paused source is historical input, never current scientific evidence.
        connection.execute("UPDATE artifacts SET state='stale' WHERE id=?", (artifact.id,))
        self._event_tx(
            connection, row, "refinement_source_checkpointed",
            {"artifact_id": artifact.id, "sha256": artifact.sha256,
             "requires_fresh_execution_and_review": True},
            stage="iterative_refine", execution_id=execution_id,
        )
        return artifact.id

    @staticmethod
    def _refinement_workspace_retry(previous, workspace, receipts):
        """Retain a prior source-only recovery after another isolated execution."""
        if len(receipts) != 1 or receipts[0].get("operation") != "execute":
            return None
        result = receipts[0].get("result", {})
        if not isinstance(result, dict):
            return None
        recovery = _unjson(previous["context_json"], {}).get("refinement_recovery", {})
        source = workspace / "stage-13/recovered-response.jsonl"
        if (
            not recovery or not source.is_file()
            or source.is_symlink() or any(parent.is_symlink() for parent in source.parents)
            or hashlib.sha256(source.read_bytes()).hexdigest() != recovery.get("sha256")
        ):
            return None
        inputs = result.get("provenance", {}).get("input_sha256", {})
        if not isinstance(inputs, dict) or "main.py" not in inputs:
            return None
        if any(not name.endswith(".py") for name in inputs):
            return None
        hashes = {name: digest for name, digest in inputs.items()
                  if name != "_researchpilot_execute.py"}
        if any(not isinstance(value, str) or len(value) != 64 for value in hashes.values()):
            return None
        return source, hashes

    def _refinement_source_attempt_tx(self, connection, row):
        """Skip only empty interrupted retries with identical scientific context."""
        empty = None
        for attempt in connection.execute(
            "SELECT * FROM stage_executions WHERE run_id=? AND revision=? "
            "AND stage='iterative_refine' ORDER BY created_at DESC,rowid DESC",
            (row["id"], row["active_revision"]),
        ).fetchall():
            if empty:
                old_context = _unjson(empty["context_json"], {})
                current_context = _unjson(attempt["context_json"], {})
                if (
                    _unjson(empty["input_json"], []) != _unjson(attempt["input_json"], [])
                    or any(old_context.get(key) != current_context.get(key)
                           for key in ("instructions", "routing_feedback"))
                ):
                    return None
            workspace = self.run_root(row["id"]).resolve() / "attempts" / attempt["id"]
            stage = workspace / "stage-13"
            if (
                attempt["status"] != "interrupted" or not attempt["finished_at"]
                or Path(attempt["workspace"]) != workspace
                or stage.is_symlink() or any(parent.is_symlink() for parent in stage.parents)
                or (stage.exists() and any(
                    path.name not in {"core-provenance.json", "refinement_log.json"}
                    or path.is_symlink() or not path.is_file() for path in stage.iterdir()
                ))
                or connection.execute(
                    "SELECT 1 FROM artifacts WHERE run_id=? AND execution_id=?",
                    (row["id"], attempt["id"]),
                ).fetchone()
                or connection.execute(
                    "SELECT 1 FROM events WHERE run_id=? AND attempt_id=? "
                    "AND kind='execution_usage'", (row["id"], attempt["id"]),
                ).fetchone()
                or connection.execute(
                    "SELECT 1 FROM model_calls WHERE run_id=? AND attempt_id=? "
                    "AND (finished=0 OR tokens IS NOT NULL)", (row["id"], attempt["id"]),
                ).fetchone()
            ):
                return attempt
            empty = attempt
        return None

    # Versioned workflow transitions. Every method below that writes state owns
    # one BEGIN IMMEDIATE transaction; callers must never split approval/publish.
    def _workflow_row(self, connection, run_id):
        row = connection.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        if row is None:
            raise KeyError(run_id)
        if row["workflow_version"] != WORKFLOW_VERSION:
            raise WorkflowConflict(
                "legacy_workflow_requires_upgrade",
                "Clone this historical run to continue with the new workflow.",
            )
        return row

    def _event_tx(self, connection, row, kind, payload=None, *, stage=None, execution_id=None):
        seq = connection.execute(
            "SELECT last_event_seq+1 FROM runs WHERE id=?", (row["id"],)
        ).fetchone()[0]
        now = utc_now().isoformat()
        connection.execute(
            "INSERT INTO events VALUES(?,?,?,?,?,?,?,?)",
            (
                row["id"],
                seq,
                f"{row['id']}:r{row['active_revision']}",
                execution_id or "system",
                kind,
                now,
                stage,
                _json(
                    _redact(payload or {}, max_string_chars=self.settings.max_event_payload_chars)
                ),
            ),
        )
        connection.execute(
            "UPDATE runs SET "
            "last_event_seq=?,state_version=state_version+1,updated_at=? WHERE id=?",
            (seq, now, row["id"]),
        )

    def _save_workflow(
        self, connection, row, state, *, status, current_stage=None, intent=None, error=None
    ):
        connection.execute(
            "UPDATE runs SET state_json=?,status=?,current_stage=?,control_intent=?,error_json=?,"
            "state_version=state_version+1,updated_at=? WHERE id=?",
            (
                _json(state),
                status,
                current_stage,
                intent,
                _json(error) if error else None,
                utc_now().isoformat(),
                row["id"],
            ),
        )

    def claim_run(self, run_id: str) -> bool:
        with self._lock, self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = self._workflow_row(connection, run_id)
            if row["status"] != "queued" or row["control_intent"]:
                return False
            state = _unjson(row["state_json"], {})
            self._save_workflow(
                connection, row, state, status="running", current_stage=state.get("next_stage")
            )
            self._event_tx(connection, row, "run_started", {"revision": row["active_revision"]})
            return True

    def begin_execution(self, run_id: str, stage: str, execution_id: str, workspace: Path) -> dict:
        with self._lock, self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = self._workflow_row(connection, run_id)
            state = _unjson(row["state_json"], {})
            if (
                row["status"] != "running"
                or row["control_intent"]
                or state.get("next_stage") != stage
            ):
                raise WorkflowConflict(
                    "execution_superseded", "The stage no longer owns the current run."
                )
            if stage not in STAGE_KEYS:
                raise WorkflowConflict("unknown_stage", "Unknown research stage.")
            predecessors = STAGE_KEYS[: STAGE_KEYS.index(stage)]
            if any(
                item["status"] != "completed"
                for item in state["stages"]
                if item["key"] in predecessors
            ):
                raise WorkflowConflict(
                    "dependencies_incomplete", "Required earlier stages have not been approved."
                )
            workspace.resolve().relative_to(self.run_root(run_id).resolve())
            inputs = []
            for artifact_row in connection.execute(
                "SELECT * FROM artifacts WHERE run_id=? AND state='valid' ORDER BY created_at,id",
                (run_id,),
            ):
                if artifact_row["stage"] not in predecessors:
                    continue
                artifact = self._artifact_from_row(artifact_row)
                path = self.artifact_path(artifact)
                if (
                    not path.is_file()
                    or hashlib.sha256(path.read_bytes()).hexdigest() != artifact.sha256
                ):
                    raise WorkflowConflict(
                        "input_artifact_changed", "A required research input is missing or changed."
                    )
                # Only original stage output paths are fed back to the core; a
                # publication package is separately supplied as a candidate.
                if artifact.logical_role and artifact.logical_role.startswith("publication:"):
                    continue
                origin = connection.execute(
                    "SELECT workspace FROM stage_executions WHERE id=?", (artifact.execution_id,)
                ).fetchone() if artifact.execution_id else None
                inputs.append(
                    {
                        "stage": artifact.stage,
                        "path": str(path),
                        "relative_path": path.relative_to(
                            Path(origin[0]) if origin else self.run_root(run_id).resolve()
                        ).as_posix(),
                        "sha256": artifact.sha256,
                        "execution_id": artifact.execution_id,
                    }
                )
            for item in state["stages"]:
                if item["key"] == stage:
                    item.update(
                        status="running",
                        execution_id=execution_id,
                        result_revision=None,
                        report=None,
                        approval_status="not_required",
                        detail=None,
                    )
            now = utc_now().isoformat()
            routing_feedback = self._effective_routing_feedback(state, stage)
            if stage == "paper_revision":
                # A quality loop or human intervention edits the exact latest revised
                # manuscript rather than discarding prior revisions back to stage-17 draft.
                seeded_previous = False
                for feedback in reversed(routing_feedback):
                    if feedback["origin_stage"] != "quality_gate":
                        continue
                    review = connection.execute(
                        "SELECT input_json FROM stage_executions WHERE id=? AND run_id=? "
                        "AND revision=?",
                        (feedback["execution_id"], run_id, row["active_revision"]),
                    ).fetchone()
                    for item in _unjson(review[0], []) if review else []:
                        if item["relative_path"] != "stage-19/paper_revised.md":
                            continue
                        source = Path(item["path"])
                        source.resolve().relative_to(self.run_root(run_id).resolve())
                        if (
                            source.is_file()
                            and hashlib.sha256(source.read_bytes()).hexdigest() == item["sha256"]
                        ):
                            inputs.append({**item, "relative_path": "stage-19/previous-paper.md"})
                            seeded_previous = True
                    break
                if not seeded_previous:
                    prior_revised = connection.execute(
                        "SELECT relative_path, sha256, execution_id FROM artifacts "
                        "WHERE run_id=? AND stage='paper_revision' AND name='paper_revised.md' "
                        "ORDER BY created_at DESC LIMIT 1",
                        (run_id,),
                    ).fetchone()
                    if prior_revised:
                        source = self.run_root(run_id) / prior_revised[0]
                        try:
                            source.resolve().relative_to(self.run_root(run_id).resolve())
                            if (
                                source.is_file()
                                and hashlib.sha256(source.read_bytes()).hexdigest()
                                == prior_revised[1]
                            ):
                                inputs.append(
                                    {
                                        "stage": "paper_revision",
                                        "path": str(source),
                                        "relative_path": "stage-19/previous-paper.md",
                                        "sha256": prior_revised[1],
                                        "execution_id": prior_revised[2],
                                    }
                                )
                        except ValueError:
                            pass
            instructions = [
                "Effective research repair directions from an earlier execution. "
                "Treat these as requirements to address and recheck, not as current scientific "
                "evidence. Later explicit user feedback takes precedence.\n" + _json(item)
                for item in routing_feedback
            ]
            instructions.extend(
                item["instruction"]
                for item in state.get("interventions", [])
                if STAGE_KEYS.index(item["restart_from"]) <= STAGE_KEYS.index(stage)
            )
            execution_context = {
                "instructions": instructions,
                "routing_feedback": routing_feedback,
            }
            recovery = None
            if stage == "code_generation":
                recovery = self._code_recovery_tx(connection, row, inputs, execution_context)
                if recovery:
                    execution_context["code_recovery"] = recovery
            elif stage == "iterative_refine":
                recovery = self._refinement_recovery_tx(connection, row, inputs, execution_context)
                if recovery:
                    execution_context["refinement_recovery"] = recovery
            elif stage == "result_analysis":
                recovery = self._analysis_recovery_tx(connection, row, inputs, execution_context)
                if recovery:
                    execution_context["analysis_recovery"] = recovery
            connection.execute(
                "INSERT INTO "
                "stage_executions(id,run_id,revision,stage,status,workspace,input_json,created_at,"
                "context_json) VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    execution_id,
                    run_id,
                    row["active_revision"],
                    stage,
                    "running",
                    str(workspace.resolve()),
                    _json(inputs),
                    now,
                    _json(execution_context),
                ),
            )
            self._save_workflow(connection, row, state, status="running", current_stage=stage)
            self._event_tx(
                connection,
                row,
                "stage_started",
                {
                    "execution_id": execution_id,
                    **(
                        {("analysis_recovery_source" if stage == "result_analysis"
                          else "code_recovery_source"): recovery["source_execution_id"]}
                        if recovery else {}
                    ),
                },
                stage=stage,
                execution_id=execution_id,
            )
            return {
                "revision": row["active_revision"],
                "inputs": inputs,
                **execution_context,
            }

    def _analysis_recovery_tx(self, connection, row, inputs: list, context: dict) -> dict | None:
        """Reuse completed analysis text after a later chart failure, never chart approval."""
        previous = connection.execute(
            "SELECT * FROM stage_executions WHERE run_id=? AND revision=? "
            "AND stage='result_analysis' AND status='failed' "
            "ORDER BY created_at DESC,rowid DESC LIMIT 1",
            (row["id"], row["active_revision"]),
        ).fetchone()
        if not previous or _unjson(previous["input_json"], []) != inputs:
            return None
        old_context = _unjson(previous["context_json"], {})
        if any(old_context.get(key) != context[key]
               for key in ("instructions", "routing_feedback")):
            return None
        root = self.run_root(row["id"]).resolve()
        workspace = root / "attempts" / previous["id"]
        if Path(previous["workspace"]) != workspace:
            return None
        stage = workspace / "stage-14"
        files = []
        for artifact in connection.execute(
            "SELECT * FROM artifacts WHERE run_id=? AND execution_id=? "
            "AND stage='result_analysis' AND state='failed' ORDER BY relative_path",
            (row["id"], previous["id"]),
        ):
            source = root / artifact["relative_path"]
            if not source.is_relative_to(stage):
                continue
            relative = source.relative_to(stage)
            if relative.as_posix() != "analysis.md" and not (
                relative.parent == Path("perspectives") and relative.suffix == ".md"
            ) and relative.as_posix() not in {
                "charts/executed_figure_review_input.json",
                "charts/executed_figure_review_response.json",
            }:
                continue
            if source.is_symlink() or any(parent.is_symlink() for parent in source.parents):
                return None
            if (not source.is_file()
                    or hashlib.sha256(source.read_bytes()).hexdigest() != artifact["sha256"]):
                raise WorkflowConflict("analysis_recovery_source_changed",
                                       "Saved analysis is missing or changed.")
            target_relative = relative.as_posix()
            if relative.parent == Path("charts"):
                target_relative = f"charts/recovered-{relative.name}"
            files.append({"path": str(source), "relative_path": target_relative,
                          "sha256": artifact["sha256"]})
        if not any(item["relative_path"] == "analysis.md" for item in files):
            return None
        return {"source_execution_id": previous["id"], "files": files}

    def _code_recovery_tx(self, connection, row, inputs: list, context: dict) -> dict | None:
        """Select failed source code as an unverified candidate, never scientific evidence."""
        previous = connection.execute(
            "SELECT * FROM stage_executions WHERE run_id=? AND revision=? "
            "AND stage='code_generation' AND status='failed' "
            "ORDER BY created_at DESC,rowid DESC LIMIT 1",
            (row["id"], row["active_revision"]),
        ).fetchone()
        if not previous or _unjson(previous["input_json"], []) != inputs:
            return None
        old_context = _unjson(previous["context_json"], {})
        if any(
            old_context.get(key) != context[key] for key in ("instructions", "routing_feedback")
        ):
            return None
        run_root = self.run_root(row["id"]).resolve()
        workspace = run_root / "attempts" / previous["id"]
        project = workspace / "stage-10" / "experiment"
        if Path(previous["workspace"]) != workspace or not project.is_dir():
            return None
        # A symlinked directory is not a registered immutable source tree.
        if any(
            part.is_symlink() for part in (workspace.parent, workspace, project.parent, project)
        ):
            return None
        files = []
        for artifact in connection.execute(
            "SELECT * FROM artifacts WHERE run_id=? AND execution_id=? "
            "AND revision_id=? AND stage='code_generation' AND state='failed' "
            "ORDER BY relative_path",
            (row["id"], previous["id"], row["active_revision"]),
        ):
            relative = PurePosixPath(artifact["relative_path"])
            if relative.is_absolute() or ".." in relative.parts:
                return None
            source = run_root / relative
            if not source.is_relative_to(project) or source.suffix != ".py":
                continue
            name = source.relative_to(project).as_posix()
            parents = source.relative_to(run_root).parents
            if source.is_symlink() or any((run_root / parent).is_symlink() for parent in parents):
                return None
            if (
                not source.is_file()
                or hashlib.sha256(source.read_bytes()).hexdigest() != artifact["sha256"]
            ):
                raise WorkflowConflict(
                    "code_recovery_source_changed",
                    "Saved experiment code is missing or changed; "
                    "revise this stage to generate a new candidate.",
                )
            files.append({"path": str(source), "relative_path": name, "sha256": artifact["sha256"]})
        names = {item["relative_path"] for item in files}
        # Do not silently recover a partial project or overlook unregistered source.
        if (
            "main.py" not in names
            or len(names) != len(files)
            or names != {path.relative_to(project).as_posix() for path in project.rglob("*.py")}
        ):
            return None
        return {"source_execution_id": previous["id"], "files": files}

    def _refinement_recovery_tx(self, connection, row, inputs: list, context: dict) -> dict | None:
        """Recover source from failed/paused drafts; execution and approval are never reused."""
        previous = self._refinement_source_attempt_tx(connection, row)
        if (
            not previous or previous["status"] not in {"failed", "interrupted"}
            or _unjson(previous["input_json"], []) != inputs
        ):
            return None
        old_context = _unjson(previous["context_json"], {})
        if any(
            old_context.get(key) != context[key] for key in ("instructions", "routing_feedback")
        ):
            return None
        run_root = self.run_root(row["id"]).resolve()
        workspace = run_root / "attempts" / previous["id"]
        source = workspace / "stage-13/port-receipts.jsonl"
        if Path(previous["workspace"]) != workspace:
            return None
        if source.is_symlink() or any(parent.is_symlink() for parent in source.parents):
            return None
        if previous["status"] == "interrupted":
            artifact = connection.execute(
                "SELECT * FROM artifacts WHERE run_id=? AND execution_id=? AND revision_id=? "
                "AND stage='iterative_refine' AND state='stale' "
                "AND logical_role='recovery:refinement_source'",
                (row["id"], previous["id"], row["active_revision"]),
            ).fetchone()
        else:
            artifact = connection.execute(
                "SELECT * FROM artifacts WHERE run_id=? AND execution_id=? AND revision_id=? "
                "AND stage='iterative_refine' AND state='failed' AND relative_path=?",
                (row["id"], previous["id"], row["active_revision"],
                 source.relative_to(run_root).as_posix()),
            ).fetchone()
        if not artifact:
            return None
        source = run_root / artifact["relative_path"]
        if source not in {
            workspace / "stage-13/port-receipts.jsonl",
            workspace / "stage-13/recovered-response.jsonl",
        } or source.is_symlink() or any(parent.is_symlink() for parent in source.parents):
            return None
        if (
            not source.is_file()
            or hashlib.sha256(source.read_bytes()).hexdigest() != artifact["sha256"]
        ):
            raise WorkflowConflict(
                "refinement_recovery_source_changed",
                "Saved refinement response is missing or changed.",
            )
        # experiment_vN is the complete accumulated draft saved before isolation.
        # Prefer it to replaying a final partial reply against the original baseline.
        projects = sorted(
            (path for path in (workspace / "stage-13").glob("experiment_v*")
             if path.name.removeprefix("experiment_v").isdigit()),
            key=lambda path: int(path.name.removeprefix("experiment_v")), reverse=True,
        )
        if projects:
            project = projects[0]
            saved_files = []
            for path in sorted(project.rglob("*.py")):
                registered = connection.execute(
                    "SELECT * FROM artifacts WHERE run_id=? AND execution_id=? AND revision_id=? "
                    "AND stage='iterative_refine' AND state IN ('failed','stale') "
                    "AND relative_path=?",
                    (row["id"], previous["id"], row["active_revision"],
                     path.relative_to(run_root).as_posix()),
                ).fetchone()
                if not registered:
                    return None
                if (path.is_symlink() or any(parent.is_symlink() for parent in path.parents)
                        or not path.is_file()
                        or hashlib.sha256(path.read_bytes()).hexdigest() != registered["sha256"]):
                    raise WorkflowConflict(
                        "refinement_recovery_source_changed", "Saved refinement draft changed."
                    )
                saved_files.append({"path": str(path),
                                    "relative_path": path.relative_to(project).as_posix(),
                                    "sha256": registered["sha256"]})
            if any(item["relative_path"] == "main.py" for item in saved_files):
                return {"source_execution_id": previous["id"], "path": str(source),
                        "sha256": artifact["sha256"], "files": saved_files}
        expected_source_sha256 = None
        if previous["status"] == "failed":
            try:
                failed_receipts = [json.loads(line) for line in
                                   source.read_text().splitlines() if line.strip()]
                retry = self._refinement_workspace_retry(previous, workspace, failed_receipts)
            except (ValueError, OSError, AttributeError):
                retry = None
            if retry:
                source, expected_source_sha256 = retry
                artifact = connection.execute(
                    "SELECT * FROM artifacts WHERE run_id=? AND execution_id=? "
                    "AND state='failed' AND relative_path=?",
                    (row["id"], previous["id"], source.relative_to(run_root).as_posix()),
                ).fetchone()
                if not artifact:
                    return None
                if hashlib.sha256(source.read_bytes()).hexdigest() != artifact["sha256"]:
                    raise WorkflowConflict(
                        "refinement_recovery_source_changed", "Saved refinement source changed."
                    )
        if source.name == "recovered-response.jsonl" and previous["status"] == "interrupted":
            diagnostic_path = workspace / "stage-13/port-receipts.jsonl"
            diagnostic = connection.execute(
                "SELECT * FROM artifacts WHERE run_id=? AND execution_id=? AND state='stale' "
                "AND logical_role='recovery:refinement_workspace_failure' AND relative_path=?",
                (row["id"], previous["id"], diagnostic_path.relative_to(run_root).as_posix()),
            ).fetchone()
            if not diagnostic or (
                not diagnostic_path.is_file() or diagnostic_path.is_symlink()
                or hashlib.sha256(diagnostic_path.read_bytes()).hexdigest() != diagnostic["sha256"]
            ):
                raise WorkflowConflict(
                    "refinement_recovery_source_changed", "Saved workspace failure changed."
                )
            try:
                diagnostic_receipts = [json.loads(line) for line in
                                       diagnostic_path.read_text().splitlines() if line.strip()]
                retry = self._refinement_workspace_retry(previous, workspace, diagnostic_receipts)
            except (ValueError, OSError):
                retry = None
            if retry is None or retry[0] != source:
                return None
            expected_source_sha256 = retry[1]
        try:
            receipts = [
                json.loads(line) for line in source.read_text().splitlines() if line.strip()
            ]
        except (OSError, ValueError):
            return None
        if (
            not receipts or any(not isinstance(item, dict) for item in receipts)
            or not any(item.get("operation") == "model" for item in receipts)
        ):
            return None
        recovery = {
            "source_execution_id": previous["id"],
            "path": str(source), "sha256": artifact["sha256"],
        }
        inherited = workspace / "stage-13/recovered-response.jsonl"
        if inherited != source:
            registered = connection.execute(
                "SELECT * FROM artifacts WHERE run_id=? AND execution_id=? AND revision_id=? "
                "AND stage='iterative_refine' AND state IN ('failed','stale') AND relative_path=?",
                (row["id"], previous["id"], row["active_revision"],
                 inherited.relative_to(run_root).as_posix()),
            ).fetchone()
            if registered:
                if (inherited.is_symlink() or not inherited.is_file()
                        or hashlib.sha256(inherited.read_bytes()).hexdigest()
                        != registered["sha256"]):
                    raise WorkflowConflict(
                        "refinement_recovery_source_changed", "Prior refinement source changed."
                    )
                recovery["prior_response"] = {"path": str(inherited),
                                              "sha256": registered["sha256"]}
        if expected_source_sha256:
            recovery["expected_source_sha256"] = expected_source_sha256
        return recovery

    @staticmethod
    def _effective_routing_feedback(state: dict, stage: str) -> list[dict]:
        order = STAGE_KEYS.index(stage)
        return [
            item
            for item in state.get("routing_feedback", [])
            if item["status"] == "active"
            and STAGE_KEYS.index(item["restart_from"]) <= order
            and order <= STAGE_KEYS.index(item["origin_stage"])
        ]

    def execution_current(self, run_id: str, execution_id: str, revision: int) -> bool:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT status,active_revision,control_intent,state_json FROM runs WHERE id=?",
                (run_id,),
            ).fetchone()
            if (
                not row
                or row["status"] != "running"
                or row["active_revision"] != revision
                or row["control_intent"]
            ):
                return False
            return any(
                item.get("execution_id") == execution_id and item["status"] == "running"
                for item in _unjson(row["state_json"], {}).get("stages", [])
            )

    def _register_output_tx(self, connection, row, execution, output):
        path = Path(output["path"]).resolve()
        path.relative_to(Path(execution["workspace"]).resolve())
        relative = path.relative_to(self.run_root(row["id"]).resolve()).as_posix()
        if not path.is_file() or path.is_symlink():
            raise WorkflowConflict(
                "invalid_stage_output", "A required stage output is not a regular file."
            )
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        existing = connection.execute(
            "SELECT * FROM artifacts WHERE run_id=? AND execution_id=? AND relative_path=?",
            (row["id"], execution["id"], relative),
        ).fetchone()
        if existing:
            if existing["sha256"] != digest:
                raise WorkflowConflict("artifact_changed", "A registered stage output changed.")
            if output.get("logical_role", "").startswith("publication:"):
                connection.execute(
                    "UPDATE artifacts SET logical_role=?,visibility='deliverable' WHERE id=?",
                    (output["logical_role"], existing["id"]),
                )
                existing = connection.execute(
                    "SELECT * FROM artifacts WHERE id=?", (existing["id"],)
                ).fetchone()
            return self._artifact_from_row(existing)
        artifact_id = uuid.uuid4().hex
        media_type = (
            output.get("media_type")
            or mimetypes.guess_type(path.name)[0]
            or "application/octet-stream"
        )
        connection.execute(
            "INSERT INTO "
            "artifacts(id,run_id,revision_id,stage,kind,name,relative_path,sha256,state,created_at,"
            "logical_role,visibility,execution_id,media_type) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                artifact_id,
                row["id"],
                row["active_revision"],
                execution["stage"],
                output.get("kind", "research_output"),
                output.get("name") or path.name,
                relative,
                digest,
                "valid",
                utc_now().isoformat(),
                output.get("logical_role"),
                output.get("visibility", "process"),
                execution["id"],
                media_type,
            ),
        )
        return self._artifact_from_row(
            connection.execute("SELECT * FROM artifacts WHERE id=?", (artifact_id,)).fetchone()
        )

    def _validate_candidate(self, candidate: dict, run_id: str, *, verified: bool):
        root = Path(candidate["root"]).resolve()
        root.relative_to(self.run_root(run_id).resolve())
        files = candidate.get("files", [])
        names = set()
        for item in files:
            logical = PurePosixPath(item["logical_path"])
            if logical.is_absolute() or ".." in logical.parts or str(logical) in names:
                raise WorkflowConflict(
                    "publication_invalid", "Publication has an unsafe or duplicate file path."
                )
            names.add(str(logical))
            path = Path(item["path"])
            path = (root / path).resolve() if not path.is_absolute() else path.resolve()
            path.relative_to(root)
            if (
                not path.is_file()
                or hashlib.sha256(path.read_bytes()).hexdigest() != item["sha256"]
            ):
                raise WorkflowConflict(
                    "publication_changed", "The publication candidate has missing or changed files."
                )
        primary = root / candidate.get("primary_pdf_path", "paper.pdf")
        primary.resolve().relative_to(root)
        if (
            "paper.pdf" not in names
            or not primary.is_file()
            or not primary.read_bytes().startswith(b"%PDF-")
        ):
            raise WorkflowConflict("publication_pdf_missing", "A valid candidate PDF is required.")
        if verified:
            if (
                not candidate.get("verified")
                or candidate.get("unresolved_issues")
                or not candidate.get("checks")
                or any(check["status"] != "passed" for check in candidate["checks"])
            ):
                raise WorkflowConflict(
                    "publication_not_verified",
                    "The exact publication candidate has unresolved checks.",
                )
            for prefix in ("paper-source/", "code/", "data/"):
                if not any(name.startswith(prefix) for name in names):
                    raise WorkflowConflict(
                        "publication_incomplete",
                        "The publication lacks required source, code, or data files.",
                    )
            if not {"README.md", "manifest.json"}.issubset(names):
                raise WorkflowConflict(
                    "publication_incomplete",
                    "The publication lacks reproduction instructions or manifest.",
                )

    def _candidate_tx(self, connection, row, state, execution, candidate, *, allow_failed=False):
        candidate = dict(candidate)
        if not (allow_failed and execution["stage"] == "citation_verify"):
            self._validate_candidate(
                candidate,
                row["id"],
                verified=execution["stage"] == "citation_verify"
                and candidate.get("verified", False),
            )
        previous = connection.execute(
            "SELECT * FROM publications WHERE id=?", (candidate["id"],)
        ).fetchone()
        if execution["stage"] == "citation_verify":
            if not previous or state.get("publication_id") != candidate["id"]:
                raise WorkflowConflict(
                    "publication_superseded", "Final verification must bind the current candidate."
                )
            old = _unjson(previous["candidate_json"], {})
            immutable = ("id", "root", "document_digest", "files", "primary_pdf_path")
            if any(candidate.get(key) != old.get(key) for key in immutable):
                raise WorkflowConflict(
                    "publication_changed", "Final verification cannot modify candidate contents."
                )
            candidate["artifact_ids"] = old["artifact_ids"]
            candidate["file_artifacts"] = old["file_artifacts"]
            connection.execute(
                "UPDATE publications SET candidate_json=? WHERE id=?",
                (_json(candidate), candidate["id"]),
            )
        else:
            if execution["stage"] != "export_publish" or previous:
                raise WorkflowConflict(
                    "publication_invalid", "A new candidate must originate in the export stage."
                )
            candidate["artifact_ids"], candidate["file_artifacts"] = [], {}
            for item in candidate["files"]:
                path = Path(item["path"])
                if not path.is_absolute():
                    path = Path(candidate["root"]) / path
                artifact = self._register_output_tx(
                    connection,
                    row,
                    execution,
                    {
                        "path": str(path),
                        "kind": item.get("role", "publication_file"),
                        "logical_role": "publication:" + item["logical_path"],
                        "visibility": "deliverable",
                        "name": Path(item["logical_path"]).name,
                        "media_type": item.get("media_type"),
                    },
                )
                candidate["artifact_ids"].append(artifact.id)
                candidate["file_artifacts"][item["logical_path"]] = artifact.id
            connection.execute(
                "INSERT INTO publications VALUES(?,?,?,?,?,?,?)",
                (
                    candidate["id"],
                    row["id"],
                    row["active_revision"],
                    execution["id"],
                    "draft",
                    _json(candidate),
                    utc_now().isoformat(),
                ),
            )
            state["publication_id"] = candidate["id"]
        return candidate

    def commit_stage_result(self, run_id: str, execution_id: str, result: dict) -> str:
        with self._lock, self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = self._workflow_row(connection, run_id)
            state = _unjson(row["state_json"], {})
            execution = connection.execute(
                "SELECT * FROM stage_executions WHERE id=? AND run_id=?", (execution_id, run_id)
            ).fetchone()
            if (
                not execution
                or execution["status"] != "running"
                or row["active_revision"] != execution["revision"]
                or row["status"] != "running"
                or row["control_intent"]
            ):
                raise WorkflowConflict(
                    "execution_superseded", "A late stage result cannot alter the current run."
                )
            stage = execution["stage"]
            current = next(item for item in state["stages"] if item["key"] == stage)
            if current.get("execution_id") != execution_id:
                raise WorkflowConflict(
                    "execution_superseded", "The stage result belongs to an old execution."
                )
            if (
                not isinstance(result, dict)
                or not result.get("summary")
                or not result.get("outputs")
            ):
                raise WorkflowConflict(
                    "stage_contract_failed", "A stage must produce a report and actual outputs."
                )
            decision = result.get("decision") or {"action": "continue"}
            action = decision.get("action")
            if action not in {"continue", "refine", "pivot"}:
                raise WorkflowConflict("invalid_routing", "Unknown research routing decision.")
            restart = decision.get("restart_from") if action != "continue" else None
            if restart and (
                restart not in STAGE_KEYS or STAGE_KEYS.index(restart) > STAGE_KEYS.index(stage)
            ):
                raise WorkflowConflict(
                    "invalid_routing", "A research loop must target an affected earlier stage."
                )
            if action != "continue" and not restart:
                raise WorkflowConflict(
                    "invalid_routing", "A research loop needs an explicit destination."
                )
            checks = result.get("checks", [])
            if any(check.get("status") != "passed" for check in checks) and not restart:
                raise WorkflowConflict("stage_checks_failed", "Required stage checks did not pass.")
            artifacts = [
                self._register_output_tx(connection, row, execution, output)
                for output in result["outputs"]
            ]
            candidate = None
            if result.get("publication_candidate"):
                candidate = self._candidate_tx(
                    connection,
                    row,
                    state,
                    execution,
                    result["publication_candidate"],
                    allow_failed=bool(restart),
                )
            if stage in {"export_publish", "citation_verify"} and not candidate and not restart:
                raise WorkflowConflict(
                    "publication_missing",
                    "This stage must return the current publication candidate.",
                )
            report = StageReport(
                id=uuid.uuid4().hex,
                stage=stage,
                execution_id=execution_id,
                revision_id=row["active_revision"],
                summary=result["summary"],
                findings=result.get("findings", []),
                limitations=result.get("limitations", []),
                checks=checks,
                changes_from_previous=result.get(
                    "changes_from_previous",
                    [
                        item["instruction"]
                        for item in state.get("interventions", [])
                        if item["revision_id"] == row["active_revision"]
                    ],
                ),
                artifact_ids=list(
                    dict.fromkeys(
                        [item.id for item in artifacts] + (candidate or {}).get("artifact_ids", [])
                    )
                ),
                next_stage=restart or following(stage),
                created_at=utc_now(),
            )
            current.update(
                status="completed",
                report=report.model_dump(mode="json"),
                result_revision=row["active_revision"],
                detail=report.summary,
            )
            allowed_updates = {
                "brief",
                "plan",
                "sources",
                "experiments",
                "analysis",
                "paper_markdown",
                "review",
            }
            updates = result.get("state_updates", {})
            state.update(
                _redact({key: value for key, value in updates.items() if key in allowed_updates})
            )
            connection.execute(
                "UPDATE stage_executions SET "
                "status='completed',result_json=?,report_json=?,finished_at=? WHERE "
                "id=?",
                (
                    _json(_redact(result)),
                    report.model_dump_json(),
                    utc_now().isoformat(),
                    execution_id,
                ),
            )
            self._event_tx(
                connection,
                row,
                "stage_report",
                {"report_id": report.id, "execution_id": execution_id},
                stage=stage,
                execution_id=execution_id,
            )
            if row["mode"] == "manual" or stage in _unjson(row["review_stages_json"], []):
                gate = StageApproval(
                    id=uuid.uuid4().hex,
                    stage=stage,
                    execution_id=execution_id,
                    report_id=report.id,
                    revision_id=row["active_revision"],
                    candidate_id=(candidate or {}).get("id"),
                    status="pending",
                    created_at=utc_now(),
                )
                connection.execute(
                    "INSERT INTO stage_approvals VALUES(?,?,?,?,?,?,?)",
                    (
                        gate.id,
                        run_id,
                        stage,
                        execution_id,
                        row["active_revision"],
                        "pending",
                        gate.model_dump_json(),
                    ),
                )
                current.update(status="waiting_for_user", approval_status="pending")
                self._save_workflow(
                    connection, row, state, status="waiting_for_user", current_stage=stage
                )
                self._event_tx(
                    connection,
                    row,
                    "stage_approval_requested",
                    {"approval_id": gate.id, "report_id": report.id},
                    stage=stage,
                    execution_id=execution_id,
                )
                return "waiting"
            current["approval_status"] = "not_required"
            return self._advance_tx(connection, row, state, execution, result)

    def _advance_tx(self, connection, row, state, execution, result):
        stage = execution["stage"]
        approval = self._approved_result_tx(connection, row, state, execution)
        decision = result.get("decision") or {"action": "continue"}
        restart = decision.get("restart_from") if decision.get("action") != "continue" else None
        if restart:
            loops = state.setdefault("loop_counts", {})
            count = loops.get(stage, 0) + 1
            if count > self.settings.max_research_loops:
                raise WorkflowConflict(
                    "research_loop_budget_exhausted",
                    "Research refinement limit reached; revise the protocol or resources.",
                )
            loops[stage] = count
            origin_report = next(item["report"] for item in state["stages"] if item["key"] == stage)
            # Reports/artifacts become historical below. Keep the accepted correction
            # itself durable so downstream input selection cannot discard its purpose.
            feedback = _redact(
                {
                    "id": uuid.uuid4().hex,
                    "origin_stage": stage,
                    "execution_id": execution["id"],
                    "report_id": origin_report["id"],
                    "revision_id": row["active_revision"],
                    "approval_id": approval["id"] if approval else None,
                    "approval_status": "approved" if approval else "not_required",
                    "restart_from": restart,
                    "decision": decision,
                    "summary": result["summary"],
                    "findings": result.get("findings", []),
                    "checks": result.get("checks", []),
                    "limitations": result.get("limitations", []),
                    "requested_changes": result.get("requested_changes", []),
                    "created_at": utc_now().isoformat(),
                    "status": "active",
                }
            )
            self._resolve_routing_feedback(state, stage, "superseded", execution["id"])
            state.setdefault("routing_feedback", []).append(feedback)
            self._invalidate_tx(connection, row, state, restart)
            state["next_stage"] = restart
            self._save_workflow(connection, row, state, status="queued", current_stage=restart)
            self._event_tx(
                connection,
                row,
                "research_routed",
                {**decision, "feedback_id": feedback["id"]},
                stage=stage,
                execution_id=execution["id"],
            )
            return "queued"
        self._resolve_routing_feedback(state, stage, "resolved", execution["id"])
        if stage == STAGE_KEYS[-1]:
            return self._finalize_tx(connection, row, state, execution)
        state["next_stage"] = following(stage)
        self._save_workflow(
            connection, row, state, status="queued", current_stage=state["next_stage"]
        )
        self._event_tx(
            connection,
            row,
            "stage_completed",
            {"next_stage": state["next_stage"]},
            stage=stage,
            execution_id=execution["id"],
        )
        return "queued"

    @staticmethod
    def _resolve_routing_feedback(state, origin_stage, status, execution_id):
        for feedback in state.get("routing_feedback", []):
            if feedback["origin_stage"] == origin_stage and feedback["status"] == "active":
                feedback.update(
                    status=status,
                    resolved_at=utc_now().isoformat(),
                    resolved_by_execution_id=execution_id,
                )

    def _finalize_tx(self, connection, row, state, execution):
        self._approved_result_tx(connection, row, state, execution)
        if any(item["status"] != "completed" for item in state["stages"]):
            raise WorkflowConflict(
                "workflow_incomplete", "All research stages must complete before final delivery."
            )
        candidate_row = connection.execute(
            "SELECT * FROM publications WHERE id=? AND run_id=? AND revision=?",
            (state.get("publication_id"), row["id"], row["active_revision"]),
        ).fetchone()
        if not candidate_row:
            raise WorkflowConflict(
                "publication_missing", "No current publication candidate is available."
            )
        candidate = _unjson(candidate_row["candidate_json"], {})
        self._validate_candidate(candidate, row["id"], verified=True)
        if row["control_intent"] or row["status"] == "cancelled":
            raise WorkflowConflict(
                "invalid_transition", "Cancellation or pause prevents finalization."
            )
        connection.execute(
            "UPDATE publications SET status='ready' WHERE id=?", (candidate_row["id"],)
        )
        state["next_stage"] = None
        self._save_workflow(
            connection, row, state, status="completed", current_stage=execution["stage"]
        )
        self._event_tx(
            connection,
            row,
            "publication_ready",
            {"candidate_id": candidate_row["id"]},
            stage=execution["stage"],
            execution_id=execution["id"],
        )
        self._event_tx(
            connection,
            row,
            "run_completed",
            {"candidate_id": candidate_row["id"]},
            execution_id=execution["id"],
        )
        return "completed"

    @staticmethod
    def _approved_result_tx(connection, row, state, execution):
        """A saved exact-result gate is authoritative regardless of current settings."""
        stage = next(item for item in state["stages"] if item["key"] == execution["stage"])
        gate = connection.execute(
            "SELECT * FROM stage_approvals WHERE run_id=? AND execution_id=?",
            (row["id"], execution["id"]),
        ).fetchone()
        if gate:
            saved = _unjson(gate["approval_json"], {})
            if (
                gate["status"] != "approved"
                or gate["revision"] != execution["revision"]
                or gate["revision"] != row["active_revision"]
                or saved.get("report_id") != (stage.get("report") or {}).get("id")
                or (
                    saved.get("candidate_id") is not None
                    and saved["candidate_id"] != state.get("publication_id")
                )
            ):
                raise WorkflowConflict(
                    "stage_approval_required",
                    "Approve the exact saved stage result before continuing.",
                )
        elif stage.get("approval_status") != "not_required":
            raise WorkflowConflict(
                "stage_approval_required", "The stage result requires its saved approval."
            )
        return gate

    def _invalidate_tx(self, connection, row, state, restart):
        affected = downstream(restart)
        marks = ",".join("?" for _ in affected)
        for item in state["stages"]:
            if item["key"] in affected:
                item.update(
                    status="stale" if item.get("execution_id") else "pending",
                    execution_id=None,
                    report=None,
                    result_revision=None,
                    approval_status="not_required",
                    detail=None,
                )
        connection.execute(
            f"UPDATE artifacts SET state='stale' WHERE run_id=? AND stage IN ({marks}) "
            f"AND state='valid'",
            (row["id"], *affected),
        )
        for gate_row in connection.execute(
            f"SELECT * FROM stage_approvals WHERE run_id=? AND stage IN ({marks}) AND "
            f"status IN ('pending','approved')",
            (row["id"], *affected),
        ).fetchall():
            gate = _unjson(gate_row["approval_json"], {})
            gate.update(status="superseded", resolved_at=utc_now().isoformat())
            connection.execute(
                "UPDATE stage_approvals SET status='superseded',approval_json=? WHERE id=?",
                (_json(gate), gate_row["id"]),
            )
        if state.get("publication_id"):
            connection.execute(
                "UPDATE publications SET status='superseded' WHERE id=?", (state["publication_id"],)
            )
        state["publication_id"] = None
        field_stages = {
            "brief": "topic_init",
            "sources": "literature_collect",
            "plan": "experiment_design",
            "experiments": "experiment_run",
            "analysis": "result_analysis",
            "paper_markdown": "paper_draft",
            "review": "peer_review",
        }
        for key, owner in field_stages.items():
            if owner in affected:
                state[key] = [] if key == "sources" else None

    def _revise_tx(self, connection, row, state, restart, instruction):
        self._invalidate_tx(connection, row, state, restart)
        revision = row["active_revision"] + 1
        now = utc_now().isoformat()
        intervention = {
            "id": uuid.uuid4().hex,
            "instruction": instruction,
            "revision_id": revision,
            "restart_from": restart,
            "created_at": now,
            "effective_at": restart,
        }
        state.setdefault("interventions", []).append(intervention)
        state["next_stage"] = restart
        connection.execute(
            "UPDATE revisions SET status='superseded' WHERE run_id=? AND status='active'",
            (row["id"],),
        )
        connection.execute(
            "INSERT INTO revisions VALUES(?,?,?,?,?,?,?)",
            (row["id"], revision, row["active_revision"], instruction, restart, now, "active"),
        )
        connection.execute(
            "INSERT INTO interventions VALUES(?,?,?,?,?,?,?)",
            (intervention["id"], row["id"], revision, instruction, restart, now, restart),
        )
        connection.execute("UPDATE runs SET active_revision=? WHERE id=?", (revision, row["id"]))
        self._save_workflow(connection, row, state, status="queued", current_stage=restart)
        new_row = connection.execute("SELECT * FROM runs WHERE id=?", (row["id"],)).fetchone()
        self._event_tx(
            connection,
            new_row,
            "revision_queued",
            {"restart_from": restart, "intervention_id": intervention["id"]},
        )

    def decide_stage(
        self, run_id: str, stage: str, command: StageDecision, *, revise: bool
    ) -> tuple[str, bool]:
        body = _json(
            {"stage": stage, "action": "revise" if revise else "approve", **command.model_dump()}
        )
        with self._lock, self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = self._workflow_row(connection, run_id)
            previous = connection.execute(
                "SELECT * FROM workflow_commands WHERE run_id=? AND idempotency_key=?",
                (run_id, command.idempotency_key),
            ).fetchone()
            if previous:
                if previous["request_json"] != body:
                    raise WorkflowConflict(
                        "idempotency_conflict",
                        "This command key was already used with different input.",
                    )
                return previous["id"], True
            gate_row = connection.execute(
                "SELECT * FROM stage_approvals WHERE id=? AND run_id=?",
                (command.approval_id, run_id),
            ).fetchone()
            if (
                row["status"] != "waiting_for_user"
                or row["control_intent"]
                or not gate_row
                or gate_row["status"] != "pending"
                or row["active_revision"] != command.expected_revision
                or gate_row["revision"] != command.expected_revision
                or gate_row["execution_id"] != command.execution_id
                or gate_row["stage"] != stage
            ):
                raise WorkflowConflict(
                    "stale_approval",
                    "The decision does not match the current pending stage result.",
                )
            if revise and (not command.instruction or not command.instruction.strip()):
                raise WorkflowConflict(
                    "instruction_required", "Describe the changes required for this stage."
                )
            state = _unjson(row["state_json"], {})
            gate = _unjson(gate_row["approval_json"], {})
            gate.update(
                status="changes_requested" if revise else "approved",
                resolved_at=utc_now().isoformat(),
            )
            connection.execute(
                "UPDATE stage_approvals SET status=?,approval_json=? WHERE id=?",
                (gate["status"], _json(gate), gate["id"]),
            )
            self._event_tx(
                connection,
                row,
                "stage_changes_requested" if revise else "stage_approved",
                {"approval_id": gate["id"], "report_id": gate["report_id"]},
                stage=stage,
                execution_id=command.execution_id,
            )
            if revise:
                self._revise_tx(
                    connection, row, state, feedback_restart(stage), command.instruction.strip()
                )
            else:
                execution = connection.execute(
                    "SELECT * FROM stage_executions WHERE id=?", (command.execution_id,)
                ).fetchone()
                for item in state["stages"]:
                    if item["key"] == stage:
                        item.update(status="completed", approval_status="approved")
                self._advance_tx(
                    connection, row, state, execution, _unjson(execution["result_json"], {})
                )
            command_id = uuid.uuid4().hex
            connection.execute(
                "INSERT INTO workflow_commands VALUES(?,?,?,?,?)",
                (command_id, run_id, command.idempotency_key, body, utc_now().isoformat()),
            )
            return command_id, False

    def revise_run(self, run_id: str, restart: str, instruction: str):
        restart = feedback_restart(restart)
        if not instruction.strip():
            raise WorkflowConflict(
                "instruction_required", "Describe the requested research change."
            )
        with self._lock, self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = self._workflow_row(connection, run_id)
            if row["status"] == "cancelled":
                raise WorkflowConflict("invalid_transition", "A cancelled run cannot be revised.")
            state = _unjson(row["state_json"], {})
            if any(
                item["status"] != "completed"
                for item in state["stages"][: STAGE_KEYS.index(restart)]
            ):
                raise WorkflowConflict(
                    "dependencies_incomplete",
                    "Complete or approve earlier stages before revising this stage.",
                )
            self._revise_tx(connection, row, state, restart, instruction.strip())

    def control_run(self, run_id: str, action: str, *, active: bool = False):
        with self._lock, self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = self._workflow_row(connection, run_id)
            state = _unjson(row["state_json"], {})
            status = row["status"]
            if action == "cancel":
                if status in {"completed", "cancelled"}:
                    return
                for gate_row in connection.execute(
                    "SELECT * FROM stage_approvals WHERE run_id=? AND status='pending'", (run_id,)
                ).fetchall():
                    gate = _unjson(gate_row["approval_json"], {})
                    gate.update(status="cancelled", resolved_at=utc_now().isoformat())
                    connection.execute(
                        "UPDATE stage_approvals SET status='cancelled',approval_json=? WHERE id=?",
                        (_json(gate), gate_row["id"]),
                    )
                    for item in state["stages"]:
                        if item["key"] == gate["stage"]:
                            item["approval_status"] = "cancelled"
                self._save_workflow(
                    connection,
                    row,
                    state,
                    status="cancelled",
                    current_stage=row["current_stage"],
                    intent="cancel",
                )
                self._event_tx(connection, row, "run_cancelled")
            elif action == "pause":
                if status in {"completed", "failed", "cancelled"}:
                    raise WorkflowConflict("invalid_transition", "This run cannot be paused.")
                if status == "paused":
                    return
                pausing = active and status == "running"
                self._save_workflow(
                    connection,
                    row,
                    state,
                    status="pausing" if pausing else "paused",
                    current_stage=row["current_stage"],
                    intent="pause",
                )
                self._event_tx(connection, row, "pause_requested" if pausing else "run_paused")
            elif action == "resume":
                if status == "waiting_for_user":
                    raise WorkflowConflict(
                        "stage_approval_required",
                        "Approve or revise the pending stage; resume does not approve.",
                    )
                if status in {"running", "queued"}:
                    return
                if status not in {"paused", "failed"}:
                    raise WorkflowConflict("invalid_transition", "This run cannot be resumed.")
                pending = connection.execute(
                    "SELECT 1 FROM stage_approvals WHERE run_id=? AND status='pending'", (run_id,)
                ).fetchone()
                self._save_workflow(
                    connection,
                    row,
                    state,
                    status="waiting_for_user" if pending else "queued",
                    current_stage=row["current_stage"],
                )
                self._event_tx(connection, row, "run_resumed", {"approval_pending": bool(pending)})

    def finish_interrupted(self, run_id: str, *, error=None, paused=False, failure_details=None):
        with self._lock, self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = self._workflow_row(connection, run_id)
            if row["status"] in {"cancelled", "queued", "waiting_for_user", "completed"}:
                return
            state = _unjson(row["state_json"], {})
            status = "paused" if paused or row["control_intent"] == "pause" else "failed"
            for item in state["stages"]:
                if item["status"] == "running":
                    item["status"] = "failed" if status == "failed" else "pending"
                    if status == "failed" and error:
                        execution = connection.execute(
                            "SELECT * FROM stage_executions WHERE id=?", (item.get("execution_id"),)
                        ).fetchone()
                        details = failure_details if isinstance(failure_details, dict) else {}
                        artifact_ids = []
                        for output in details.get("outputs", []):
                            try:
                                artifact = self._register_output_tx(
                                    connection, row, execution, output
                                )
                            except (KeyError, ValueError, OSError, WorkflowConflict):
                                continue
                            artifact_ids.append(artifact.id)
                            connection.execute(
                                "UPDATE artifacts SET state='failed' WHERE id=?", (artifact.id,)
                            )
                        report = StageReport(
                            id=uuid.uuid4().hex,
                            stage=item["key"],
                            execution_id=item["execution_id"],
                            revision_id=row["active_revision"],
                            summary=error["message"],
                            limitations=[error["message"]],
                            checks=[
                                {
                                    "name": error["code"],
                                    "status": "failed",
                                    "detail": error["message"],
                                }
                            ],
                            artifact_ids=artifact_ids,
                            next_stage=item["key"],
                            created_at=utc_now(),
                        )
                        item["report"] = report.model_dump(mode="json")
                        item["result_revision"] = row["active_revision"]
                        connection.execute(
                            "UPDATE stage_executions SET report_json=? WHERE id=?",
                            (report.model_dump_json(), item["execution_id"]),
                        )
                    connection.execute(
                        "UPDATE stage_executions SET status=?,finished_at=? WHERE id=?",
                        (
                            "interrupted" if status == "paused" else "failed",
                            utc_now().isoformat(),
                            item.get("execution_id"),
                        ),
                    )
            self._save_workflow(
                connection,
                row,
                state,
                status=status,
                current_stage=row["current_stage"],
                error=error,
            )
            self._event_tx(
                connection, row, "run_paused" if status == "paused" else "run_failed", error or {}
            )

    def _deliverables(self, connection, row, state, artifacts):
        history = f"/api/runs/{row['id']}/artifacts?view=history"
        candidate_row = connection.execute(
            "SELECT * FROM publications WHERE id=? AND run_id=?",
            (state.get("publication_id"), row["id"]),
        ).fetchone()
        if not candidate_row:
            return DeliverablesSnapshot(history_url=history)
        candidate = _unjson(candidate_row["candidate_json"], {})
        by_id = {item.id: item for item in artifacts if item.state == "valid"}
        groups = {"paper": [], "code": [], "data_and_figures": []}
        for name, artifact_id in candidate.get("file_artifacts", {}).items():
            if artifact_id not in by_id or name in {"README.md", "manifest.json"}:
                continue
            key = (
                "paper"
                if name == "paper.pdf" or name.startswith("paper-source/")
                else "code"
                if name.startswith("code/")
                else "data_and_figures"
            )
            groups[key].append(by_id[artifact_id])
        primary = by_id.get(candidate.get("file_artifacts", {}).get("paper.pdf"))
        issues = candidate.get("unresolved_issues", [])
        status = candidate_row["status"]
        if status != "ready":
            status = "blocked" if issues else "draft"
        return DeliverablesSnapshot(
            status=status,
            candidate_id=candidate["id"],
            primary_pdf=primary,
            groups=[
                {"key": key, "title": title, "artifacts": groups[key]}
                for key, title in (
                    ("paper", "论文与源码"),
                    ("code", "实验代码"),
                    ("data_and_figures", "数据与图表"),
                )
            ],
            checks=candidate.get("checks", []),
            unresolved_issues=issues,
            history_url=history,
        )

    def current_candidate(self, run_id: str) -> dict | None:
        with self._connection() as connection:
            connection.execute("BEGIN")
            row = self._workflow_row(connection, run_id)
            state = _unjson(row["state_json"], {})
            candidate = connection.execute(
                "SELECT candidate_json FROM publications WHERE id=? AND run_id=?",
                (state.get("publication_id"), run_id),
            ).fetchone()
            return _unjson(candidate[0], {}) if candidate else None

    def candidate_workspace(self, run_id: str) -> str:
        with self._connection() as connection:
            row = self._workflow_row(connection, run_id)
            candidate_id = _unjson(row["state_json"], {}).get("publication_id")
            result = connection.execute(
                "SELECT e.workspace FROM publications p "
                "JOIN stage_executions e ON e.id=p.execution_id "
                "WHERE p.id=? AND p.run_id=?",
                (candidate_id, run_id),
            ).fetchone()
            if not result:
                raise WorkflowConflict(
                    "publication_missing", "The current candidate has no owning execution."
                )
            return result[0]

    def publication_files(self, run_id: str) -> list[tuple[Path, str]]:
        with self._connection() as connection:
            connection.execute("BEGIN")
            row = self._workflow_row(connection, run_id)
            state = _unjson(row["state_json"], {})
            publication = connection.execute(
                "SELECT * FROM publications WHERE id=? AND status='ready'",
                (state.get("publication_id"),),
            ).fetchone()
            if row["status"] != "completed" or not publication:
                raise WorkflowConflict(
                    "publication_not_ready",
                    "The final verified publication is not ready. Drafts remain "
                    "available in history.",
                )
            candidate = _unjson(publication["candidate_json"], {})
            self._validate_candidate(candidate, run_id, verified=True)
            root = Path(candidate["root"])
            return [
                (
                    Path(item["path"]) if Path(item["path"]).is_absolute() else root / item["path"],
                    item["logical_path"],
                )
                for item in candidate["files"]
            ]

    def add_usage(self, run_id: str, *, calls=0, tokens=0, cpu_seconds=0, model=None):
        with self._lock, self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
            if not row:
                raise KeyError(run_id)
            usage = _unjson(row["usage_json"], {})
            for key, amount in (("calls", calls), ("tokens", tokens), ("cpu_seconds", cpu_seconds)):
                usage[key] = max(0, int(usage.get(key, 0)) + amount)
            models = _unjson(row["actual_models_json"], [])
            if model and model not in models:
                models.append(model)
            connection.execute(
                "UPDATE runs SET "
                "usage_json=?,actual_models_json=?,state_version=state_version+1,updated_at=? "
                "WHERE id=?",
                (_json(usage), _json(models), utc_now().isoformat(), run_id),
            )

    def reserve_model_call(
        self,
        run_id: str,
        *,
        request_id: str,
        revision: int,
        attempt_id: str,
        stage: str,
        model: str,
        reserved_tokens: int,
    ) -> dict:
        with self._lock, self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = self._workflow_row(connection, run_id)
            previous = connection.execute(
                "SELECT * FROM model_calls WHERE request_id=?", (request_id,)
            ).fetchone()
            if previous:
                if (
                    previous["run_id"],
                    previous["revision"],
                    previous["attempt_id"],
                    previous["stage"],
                    previous["model"],
                ) != (run_id, revision, attempt_id, stage, model):
                    raise WorkflowConflict(
                        "model_request_conflict", "Model request identity was reused."
                    )
                return _unjson(row["usage_json"], {})
            state = _unjson(row["state_json"], {})
            current = next((item for item in state["stages"] if item["key"] == stage), None)
            if (
                row["status"] != "running"
                or row["control_intent"]
                or row["active_revision"] != revision
                or not current
                or current.get("execution_id") != attempt_id
                or current["status"] != "running"
            ):
                raise WorkflowConflict(
                    "execution_superseded", "A superseded stage cannot issue model requests."
                )
            usage = _unjson(row["usage_json"], {})
            budgets = _unjson(row["budgets_json"], {})
            # Cancellation/restart can finish a request before actual usage arrives.
            # Keep that uncertainty reserved until a measured response reconciles it;
            # an explicit zero is measured usage and releases the reservation.
            held = connection.execute(
                "SELECT COALESCE(SUM(reserved_tokens),0) FROM model_calls WHERE "
                "run_id=? AND tokens IS NULL",
                (run_id,),
            ).fetchone()[0]
            if usage.get("calls", 0) >= budgets["max_calls"]:
                raise WorkflowConflict(
                    "call_budget_exhausted", "The model request budget is exhausted."
                )
            if usage.get("tokens", 0) + held + max(0, reserved_tokens) > budgets["max_tokens"]:
                raise WorkflowConflict(
                    "token_budget_exhausted",
                    "Remaining tokens cannot cover this bounded model request.",
                )
            connection.execute(
                "INSERT INTO model_calls VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    request_id,
                    run_id,
                    revision,
                    attempt_id,
                    stage,
                    model,
                    max(0, reserved_tokens),
                    None,
                    0,
                ),
            )
            usage["calls"] = usage.get("calls", 0) + 1
            models = _unjson(row["actual_models_json"], [])
            if model not in models:
                models.append(model)
            connection.execute(
                "UPDATE runs SET "
                "usage_json=?,actual_models_json=?,state_version=state_version+1,updated_at=? "
                "WHERE id=?",
                (_json(usage), _json(models), utc_now().isoformat(), run_id),
            )
            return usage

    def finish_model_call(
        self, run_id: str, request_id: str, *, tokens: int | None, model: str | None = None
    ) -> bool:
        with self._lock, self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            call = connection.execute(
                "SELECT * FROM model_calls WHERE request_id=? AND run_id=?", (request_id, run_id)
            ).fetchone()
            if not call:
                raise WorkflowConflict(
                    "model_request_unknown", "The model response has no reserved request."
                )
            if call["tokens"] is not None or (tokens is None and call["finished"]):
                return False
            connection.execute(
                "UPDATE model_calls SET tokens=?,finished=1 WHERE request_id=?",
                (max(0, tokens) if tokens is not None else None, request_id),
            )
            row = connection.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
            usage = _unjson(row["usage_json"], {})
            usage["tokens"] = usage.get("tokens", 0) + max(0, tokens or 0)
            models = _unjson(row["actual_models_json"], [])
            if model and model not in models:
                models.append(model)
            connection.execute(
                "UPDATE runs SET "
                "usage_json=?,actual_models_json=?,state_version=state_version+1,updated_at=? "
                "WHERE id=?",
                (_json(usage), _json(models), utc_now().isoformat(), run_id),
            )
            return True

    def execution_history(self, run_id: str, stage: str) -> list[dict]:
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT id,stage,revision,status,created_at,finished_at,report_json "
                "FROM stage_executions WHERE run_id=? AND stage=? ORDER BY created_at,id",
                (run_id, stage),
            ).fetchall()
            return [
                {
                    "id": row["id"],
                    "stage": row["stage"],
                    "revision_id": row["revision"],
                    "status": row["status"],
                    "created_at": row["created_at"],
                    "finished_at": row["finished_at"],
                    "report": _unjson(row["report_json"], None),
                }
                for row in rows
            ]
