from __future__ import annotations

import hashlib
import json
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
    Event,
    Intervention,
    RunCreate,
    RunError,
    RunSnapshot,
    RunStatus,
    Source,
    StageSnapshot,
    initial_stages,
    stage_index,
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

    def create_run(self, request: RunCreate, requested_model: str) -> RunSnapshot:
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
            "stages": initial_stages(),
            "interventions": [],
        }
        with self._lock, self._connection() as connection:
            connection.execute(
                """INSERT INTO runs
                   (id,topic,status,current_stage,active_revision,mode,language,dataset,
                    requested_model,actual_models_json,budgets_json,usage_json,created_at,
                    updated_at,last_event_seq,error_json,state_json)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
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
            cursor = connection.execute(
                f"UPDATE runs SET {assignments},updated_at=? WHERE id=?", params
            )
            if cursor.rowcount != 1:
                raise KeyError(run_id)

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
            budgets = _unjson(row["budgets_json"], {})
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
                """UPDATE runs SET budgets_json=?,last_event_seq=?,updated_at=? WHERE id=?""",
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
                "UPDATE runs SET state_json=?,updated_at=? WHERE id=?",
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
                "UPDATE runs SET last_event_seq=?,updated_at=? WHERE id=?",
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
                "UPDATE runs SET state_json=?,updated_at=? WHERE id=?",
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
                    "UPDATE runs SET state_json=?,updated_at=? WHERE id=?",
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
        row = self.get_row(run_id)
        if row is None:
            raise KeyError(run_id)
        state = _unjson(row["state_json"], {})
        artifacts = self.list_artifacts(run_id)
        events = self.events_after(run_id, max(0, row["last_event_seq"] - 99), 100)
        return RunSnapshot(
            id=row["id"],
            topic=row["topic"],
            status=row["status"],
            current_stage=row["current_stage"],
            active_revision=row["active_revision"],
            mode=row["mode"],
            language=row["language"],
            dataset=row["dataset"],
            requested_model=row["requested_model"],
            actual_models=_unjson(row["actual_models_json"], []),
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            budgets=BudgetInput.model_validate(_unjson(row["budgets_json"], {})),
            usage=_unjson(row["usage_json"], {"calls": 0, "tokens": 0, "cpu_seconds": 0}),
            last_event_seq=row["last_event_seq"],
            error=RunError.model_validate(_unjson(row["error_json"], None))
            if row["error_json"]
            else None,
            stages=[
                StageSnapshot.model_validate(item) for item in state.get("stages", initial_stages())
            ],
            brief=state.get("brief"),
            plan=state.get("plan"),
            sources=[Source.model_validate(item) for item in state.get("sources", [])],
            experiments=state.get("experiments"),
            analysis=state.get("analysis"),
            paper_markdown=state.get("paper_markdown"),
            review=state.get("review"),
            artifacts=artifacts,
            interventions=[
                Intervention.model_validate(item) for item in state.get("interventions", [])
            ],
            events=events,
        )

    def list_snapshots(self, limit: int = 100) -> list[RunSnapshot]:
        return [self.get_snapshot(row["id"]) for row in self.list_run_rows(limit)]

    def recover_incomplete(self) -> list[str]:
        recovered: list[str] = []
        active = (
            RunStatus.RUNNING.value,
            RunStatus.PAUSING.value,
            RunStatus.WAITING_FOR_USER.value,
        )
        with self._lock, self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            placeholders = ",".join("?" for _ in active)
            rows = connection.execute(
                f"SELECT id FROM runs WHERE status IN ({placeholders})", active
            ).fetchall()
            for row in rows:
                run_id = row["id"]
                now = utc_now().isoformat()
                error = RunError(
                    code="interrupted",
                    message=(
                        "The server restarted during this run. Review its saved outputs and "
                        "resume explicitly."
                    ),
                    recoverable=True,
                )
                connection.execute(
                    "UPDATE runs SET status=?,error_json=?,updated_at=? WHERE id=?",
                    (RunStatus.PAUSED.value, _json(error), now, run_id),
                )
                recovered.append(run_id)
        for run_id in recovered:
            self.add_event(
                run_id,
                "run_interrupted",
                {"message": "Server restart interrupted the active attempt."},
            )
        return recovered
