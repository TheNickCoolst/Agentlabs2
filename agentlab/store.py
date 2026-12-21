"""SQLite persistence for tasks, checkpoints, attempts, memory and experiments."""
from __future__ import annotations

import hashlib
import json
import math
import re
import os
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .planner import plan_hash
from .profiles import validate_profile_name
from .templates import MAX_TEMPLATE_CHARS, validate_template_name
from .types import Budget, Plan, Policy, Usage

MAX_KNOWLEDGE_CONTENT_CHARS = 6000
DEFAULT_BUSY_TIMEOUT_MS = 30000
MAX_BUSY_TIMEOUT_MS = 600000


def parse_busy_timeout_ms(raw: str | None) -> int:
    """Parse AGENTLAB_SQLITE_BUSY_TIMEOUT_MS; reject non-integers and bad ranges."""
    if raw is None or str(raw).strip() == "":
        return DEFAULT_BUSY_TIMEOUT_MS
    text = str(raw).strip()
    if not text.isdigit():
        raise ValueError(
            f"AGENTLAB_SQLITE_BUSY_TIMEOUT_MS must be an integer between 0 and "
            f"{MAX_BUSY_TIMEOUT_MS}: {raw!r}")
    value = int(text)
    if value < 0 or value > MAX_BUSY_TIMEOUT_MS:
        raise ValueError(
            f"AGENTLAB_SQLITE_BUSY_TIMEOUT_MS must be an integer between 0 and "
            f"{MAX_BUSY_TIMEOUT_MS}: {raw!r}")
    return value


SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    goal TEXT NOT NULL,
    status TEXT NOT NULL,
    plan_json TEXT NOT NULL,
    config_json TEXT NOT NULL,
    answer TEXT,
    score REAL,
    error TEXT,
    usage_json TEXT NOT NULL DEFAULT '{}',
    tags TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS subtasks (
    task_id TEXT NOT NULL,
    subtask_id TEXT NOT NULL,
    ordinal INTEGER NOT NULL,
    spec_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    result_json TEXT,
    error TEXT,
    PRIMARY KEY (task_id, subtask_id)
);
CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id TEXT NOT NULL,
    subtask_id TEXT NOT NULL,
    role TEXT NOT NULL,
    model TEXT NOT NULL,
    prompt_variant TEXT NOT NULL,
    attempt_no INTEGER NOT NULL,
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd REAL NOT NULL DEFAULT 0,
    latency_ms REAL NOT NULL DEFAULT 0,
    verified INTEGER NOT NULL DEFAULT 0,
    reward REAL NOT NULL DEFAULT 0,
    error TEXT,
    output_text TEXT,
    prompt_chars INTEGER NOT NULL DEFAULT 0,
    completion_chars INTEGER NOT NULL DEFAULT 0,
    estimator_version TEXT NOT NULL DEFAULT 'legacy-v0',
    seed INTEGER NOT NULL DEFAULT 0,
    seed_origin TEXT NOT NULL DEFAULT 'legacy',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_attempts_task ON attempts(task_id);
CREATE TABLE IF NOT EXISTS result_cache (
    cache_key TEXT PRIMARY KEY,
    subtask_kind TEXT NOT NULL,
    answer TEXT NOT NULL,
    detail TEXT,
    agent TEXT,
    model TEXT,
    prompt_variant TEXT,
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id TEXT NOT NULL,
    type TEXT NOT NULL,
    data_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_task ON events(task_id);
CREATE TABLE IF NOT EXISTS reflections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id TEXT,
    subtask_kind TEXT NOT NULL,
    error_signature TEXT NOT NULL,
    lesson TEXT NOT NULL,
    resolution TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS lesson_stats (
    lesson_key TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    injections INTEGER NOT NULL DEFAULT 0,
    successes INTEGER NOT NULL DEFAULT 0,
    last_used TEXT
);
CREATE TABLE IF NOT EXISTS error_patterns (
    signature TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    occurrences INTEGER NOT NULL DEFAULT 1,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    example TEXT NOT NULL,
    fix_hint TEXT
);
CREATE TABLE IF NOT EXISTS prompt_stats (
    role TEXT NOT NULL,
    variant TEXT NOT NULL,
    trials INTEGER NOT NULL DEFAULT 0,
    successes INTEGER NOT NULL DEFAULT 0,
    reward_sum REAL NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (role, variant)
);
CREATE TABLE IF NOT EXISTS model_stats (
    model TEXT NOT NULL,
    role TEXT NOT NULL,
    trials INTEGER NOT NULL DEFAULT 0,
    successes INTEGER NOT NULL DEFAULT 0,
    total_cost REAL NOT NULL DEFAULT 0,
    total_latency_ms REAL NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (model, role)
);
CREATE TABLE IF NOT EXISTS knowledge (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    key TEXT NOT NULL,
    content TEXT NOT NULL,
    source TEXT NOT NULL,
    confidence REAL NOT NULL DEFAULT 0.5,
    uses INTEGER NOT NULL DEFAULT 0,
    tags TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (kind, key)
);
CREATE TABLE IF NOT EXISTS knowledge_conflicts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    key TEXT NOT NULL,
    old_content TEXT NOT NULL,
    new_content TEXT NOT NULL,
    source TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS experiments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    candidate_json TEXT NOT NULL,
    baseline_json TEXT NOT NULL,
    baseline_metrics_json TEXT NOT NULL,
    candidate_metrics_json TEXT NOT NULL,
    adopted INTEGER NOT NULL DEFAULT 0,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',
    result_task_id TEXT,
    error TEXT,
    label TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    lease_owner TEXT,
    lease_expires_at REAL,
    attempts INTEGER NOT NULL DEFAULT 0,
    cancel_requested INTEGER NOT NULL DEFAULT 0,
    scheduled_at REAL,
    priority INTEGER NOT NULL DEFAULT 0,
    failures INTEGER NOT NULL DEFAULT 0,
    dead_letter INTEGER NOT NULL DEFAULT 0,
    heartbeat_failures INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS job_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL,
    event_type TEXT NOT NULL,
    data_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_job_events_job ON job_events(job_id);
CREATE TABLE IF NOT EXISTS templates (
    name TEXT PRIMARY KEY,
    template TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""
DEFAULT_JOB_LEASE_SECONDS = 120.0
DEFAULT_DEAD_LETTER_AFTER = 3
HEARTBEAT_WARNING_THRESHOLD = 3
SCHEMA_VERSION = 8
EXPORT_TABLES = ("tasks", "subtasks", "attempts", "events", "jobs", "result_cache", "templates",
                 "job_events")


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _query_terms(query: str) -> list[str]:
    return [term for term in "".join(
        ch.lower() if ch.isalnum() else " " for ch in str(query or "")
    ).split() if len(term) >= 3][:20]


def _lexical_bonus(text: str, terms: list[str]) -> float:
    if not terms:
        return 0.0
    haystack = text.lower()
    matches = sum(1 for term in terms if term in haystack)
    return min(3.0, 0.75 * matches)


class Store:
    """Thread-safe SQLite store. One short transaction per method call."""

    def __init__(self, path: str | Path, *, busy_timeout_ms: int | None = None):
        if busy_timeout_ms is None:
            busy_timeout_ms = parse_busy_timeout_ms(
                os.environ.get("AGENTLAB_SQLITE_BUSY_TIMEOUT_MS"))
        else:
            busy_timeout_ms = parse_busy_timeout_ms(str(busy_timeout_ms))
        self.busy_timeout_ms = busy_timeout_ms
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            str(self.path), check_same_thread=False, timeout=busy_timeout_ms / 1000.0)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.execute(f"PRAGMA busy_timeout={self.busy_timeout_ms}")
            self._conn.executescript(SCHEMA)
            self._migrate_jobs_locked()
            self._migrate_knowledge_locked()
            self._migrate_tasks_locked()
            self._migrate_attempts_locked()
            self._ensure_schema_version_locked()
            self._conn.commit()

    def _migrate_jobs_locked(self) -> None:
        """Add lease columns to jobs databases created by earlier versions."""
        columns = {row["name"] for row in self._conn.execute("PRAGMA table_info(jobs)")}
        additions = (
            ("lease_owner", "TEXT"),
            ("lease_expires_at", "REAL"),
            ("attempts", "INTEGER NOT NULL DEFAULT 0"),
            ("cancel_requested", "INTEGER NOT NULL DEFAULT 0"),
            ("label", "TEXT"),
            ("scheduled_at", "REAL"),
            ("priority", "INTEGER NOT NULL DEFAULT 0"),
            ("failures", "INTEGER NOT NULL DEFAULT 0"),
            ("dead_letter", "INTEGER NOT NULL DEFAULT 0"),
            ("heartbeat_failures", "INTEGER NOT NULL DEFAULT 0"),
        )
        for name, ddl in additions:
            if name not in columns:
                self._conn.execute(f"ALTER TABLE jobs ADD COLUMN {name} {ddl}")

    def _migrate_knowledge_locked(self) -> None:
        """Add the tags column to knowledge tables created by earlier versions."""
        columns = {row["name"] for row in self._conn.execute("PRAGMA table_info(knowledge)")}
        if "tags" not in columns:
            self._conn.execute("ALTER TABLE knowledge ADD COLUMN tags TEXT NOT NULL DEFAULT '[]'")

    def _migrate_tasks_locked(self) -> None:
        """Add the tags column to tasks tables created by earlier versions."""
        columns = {row["name"] for row in self._conn.execute("PRAGMA table_info(tasks)")}
        if "tags" not in columns:
            self._conn.execute("ALTER TABLE tasks ADD COLUMN tags TEXT NOT NULL DEFAULT '[]'")

    def _migrate_attempts_locked(self) -> None:
        """Add estimator, character-length and seed-origin columns to older attempts tables."""
        columns = {row["name"] for row in self._conn.execute("PRAGMA table_info(attempts)")}
        additions = (
            ("prompt_chars", "INTEGER NOT NULL DEFAULT 0"),
            ("completion_chars", "INTEGER NOT NULL DEFAULT 0"),
            ("estimator_version", "TEXT NOT NULL DEFAULT 'legacy-v0'"),
            ("seed", "INTEGER NOT NULL DEFAULT 0"),
            ("seed_origin", "TEXT NOT NULL DEFAULT 'legacy'"),
        )
        for name, ddl in additions:
            if name not in columns:
                self._conn.execute(f"ALTER TABLE attempts ADD COLUMN {name} {ddl}")

    def _ensure_schema_version_locked(self) -> None:
        row = self._conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        if row is not None:
            try:
                existing = int(json.loads(row["value"]))
            except (TypeError, ValueError, json.JSONDecodeError):
                existing = 0
            if existing > SCHEMA_VERSION:
                raise RuntimeError(
                    f"database schema version {existing} is newer than supported {SCHEMA_VERSION}")
        self._conn.execute(
            "INSERT INTO meta(key,value) VALUES('schema_version',?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (json.dumps(SCHEMA_VERSION),),
        )

    def schema_version(self) -> int:
        value = self.get_meta("schema_version", SCHEMA_VERSION)
        try:
            return int(value)
        except (TypeError, ValueError):
            return 0

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _commit(self) -> None:
        self._conn.commit()

    # ------------------------------------------------------------------ meta
    def get_meta(self, key: str, default: Any = None) -> Any:
        with self._lock:
            row = self._conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        if row is None:
            return default
        try:
            return json.loads(row["value"])
        except json.JSONDecodeError:
            return row["value"]

    def set_meta(self, key: str, value: Any) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO meta(key,value) VALUES(?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, json.dumps(value)),
            )

    def get_active_policy(self) -> Policy | None:
        raw = self.get_meta("active_policy")
        return Policy.from_dict(raw) if raw is not None else None

    def set_active_policy(self, policy: Policy) -> None:
        self.set_meta("active_policy", policy.to_dict())

    # -------------------------------------------------------------- profiles
    def save_profile(self, name: str, *, budget: dict[str, Any] | Budget,
                     policy: Policy | dict[str, Any] | None = None) -> dict[str, Any]:
        """Create or replace a named budget/policy profile inside this home."""
        clean = validate_profile_name(name)
        budget_data = (budget.to_dict() if isinstance(budget, Budget)
                       else Budget.from_dict(budget).to_dict())
        if policy is None:
            policy_data = Policy().to_dict()
        elif isinstance(policy, Policy):
            policy_data = policy.validate().to_dict()
        else:
            policy_data = Policy.from_dict(policy).to_dict()
        existing = self.get_profile(clean)
        now = utcnow()
        row = {
            "name": clean,
            "budget": budget_data,
            "policy": policy_data,
            "created_at": existing["created_at"] if existing else now,
            "updated_at": now,
        }
        self.set_meta(f"profile:{clean}", row)
        return row

    def get_profile(self, name: str) -> dict[str, Any] | None:
        clean = validate_profile_name(name)
        raw = self.get_meta(f"profile:{clean}")
        if not isinstance(raw, dict):
            return None
        try:
            return {
                "name": clean,
                "budget": Budget.from_dict(raw.get("budget")).to_dict(),
                "policy": Policy.from_dict(raw.get("policy")).to_dict(),
                "created_at": raw.get("created_at"),
                "updated_at": raw.get("updated_at"),
            }
        except (TypeError, ValueError):
            return None

    def list_profiles(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT key FROM meta WHERE key LIKE 'profile:%' ORDER BY key").fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            item = self.get_profile(str(row["key"]).split(":", 1)[1])
            if item is not None:
                out.append(item)
        return out

    def delete_profile(self, name: str) -> bool:
        clean = validate_profile_name(name)
        with self._lock, self._conn:
            cur = self._conn.execute(
                "DELETE FROM meta WHERE key=?", (f"profile:{clean}",))
            return cur.rowcount == 1

    # ----------------------------------------------------------------- tasks
    def create_task(self, task_id: str, goal: str, plan: Plan, config: dict[str, Any],
                    usage: Usage, tags: Any = None) -> None:
        now = utcnow()
        stored_config = dict(config)
        stored_config["plan_hash"] = plan_hash(plan)
        task_tags = self.normalize_tags(tags)
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO tasks(id,goal,status,plan_json,config_json,answer,score,error,"
                "usage_json,tags,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (task_id, goal, "running", json.dumps(plan.to_dict()),
                 json.dumps(stored_config),
                 None, None, None, json.dumps(usage.to_dict()), json.dumps(task_tags),
                 now, now),
            )
            for index, sub in enumerate(plan.subtasks):
                self._conn.execute(
                    "INSERT INTO subtasks(task_id,subtask_id,ordinal,spec_json,status) "
                    "VALUES(?,?,?,?,?)",
                    (task_id, sub.id, sub.ordinal if sub.ordinal else index,
                     json.dumps(sub.to_dict()), "pending"),
                )

    def _task_row(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["plan"] = json.loads(data["plan_json"])
        data["config"] = json.loads(data["config_json"])
        data["usage"] = Usage.from_dict(json.loads(data["usage_json"])).to_dict()
        try:
            tags = json.loads(data.get("tags") or "[]")
        except (TypeError, json.JSONDecodeError):
            tags = []
        data["tags"] = tags if isinstance(tags, list) else []
        return data

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        return self._task_row(row) if row else None

    def list_tasks(self, limit: int = 20, *, status: str | None = None,
                   search: str | None = None, tag: str | None = None) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if status:
            clauses.append("status=?")
            params.append(status)
        if search:
            escaped = (str(search).replace("\\", "\\\\").replace("%", "\\%")
                       .replace("_", "\\_"))
            clauses.append("LOWER(goal) LIKE ? ESCAPE '\\'")
            params.append(f"%{escaped.lower()}%")
        sql = "SELECT * FROM tasks"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY created_at DESC, rowid DESC"
        clean_tag = None
        if tag is not None:
            clean_tag = str(tag).strip().lower()[:50]
            if not clean_tag:
                raise ValueError("tag must not be empty")
        else:
            sql += " LIMIT ?"
            params.append(int(limit))
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        out = []
        for row in rows:
            item = self._task_row(row)
            item.pop("plan_json", None)
            out.append(item)
        if clean_tag is not None:
            out = [item for item in out if clean_tag in item["tags"]][:max(0, int(limit))]
        return out

    def update_task(self, task_id: str, **fields: Any) -> None:
        allowed = {"goal", "status", "plan_json", "config_json", "answer", "score", "error",
                   "usage_json"}
        clean = {k: v for k, v in fields.items() if k in allowed}
        if not clean:
            return
        clean["updated_at"] = utcnow()
        pairs = ", ".join(f"{key}=?" for key in clean)
        values = list(clean.values()) + [task_id]
        with self._lock, self._conn:
            self._conn.execute(f"UPDATE tasks SET {pairs} WHERE id=?", values)

    def save_task_usage(self, task_id: str, usage: Usage) -> None:
        self.update_task(task_id, usage_json=json.dumps(usage.to_dict()))

    def rename_task(self, task_id: str, new_id: str | None = None, *,
                    goal: str | None = None) -> dict[str, Any] | None:
        """Rename a task id and/or goal while keeping all child rows consistent."""
        clean_id = new_id.strip() if new_id is not None else None
        if clean_id is not None:
            if not clean_id or any(ch.isspace() for ch in clean_id):
                raise ValueError("task id must be non-empty without whitespace")
            if len(clean_id) > 200:
                raise ValueError("task id must be at most 200 characters")
        clean_goal = goal.strip() if goal is not None else None
        if clean_goal is not None and not clean_goal:
            raise ValueError("task goal must not be empty")
        if clean_id is None and clean_goal is None:
            raise ValueError("task rename needs a new id or --goal")
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT id FROM tasks WHERE id=?", (task_id,)).fetchone()
            if row is None:
                return None
            now = utcnow()
            changed_id = clean_id is not None and clean_id != task_id
            if changed_id and clean_id is not None:
                exists = self._conn.execute(
                    "SELECT 1 FROM tasks WHERE id=?", (clean_id,)).fetchone()
                if exists is not None:
                    raise ValueError(f"task already exists: {clean_id}")
                self._conn.execute(
                    "UPDATE tasks SET id=?, updated_at=? WHERE id=?",
                    (clean_id, now, task_id))
                for table in ("subtasks", "attempts", "events", "reflections"):
                    self._conn.execute(
                        f"UPDATE {table} SET task_id=? WHERE task_id=?",
                        (clean_id, task_id))
                self._conn.execute(
                    "UPDATE jobs SET result_task_id=? WHERE result_task_id=?",
                    (clean_id, task_id))
            elif clean_id == task_id and clean_goal is None:
                raise ValueError("task id is unchanged")
            target = clean_id if clean_id is not None else task_id
            if clean_goal is not None:
                self._conn.execute(
                    "UPDATE tasks SET goal=?, updated_at=? WHERE id=?",
                    (clean_goal, now, target))
            else:
                self._conn.execute(
                    "UPDATE tasks SET updated_at=? WHERE id=?", (now, target))
        return self.get_task(target)

    def delete_task(self, task_id: str) -> dict[str, Any] | None:
        """Delete a task and its subtasks/attempts/events; queue jobs remain."""
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT id FROM tasks WHERE id=?", (task_id,)).fetchone()
            if row is None:
                return None
            counts = {"task_id": task_id}
            for table in ("subtasks", "attempts", "events", "reflections"):
                cur = self._conn.execute(
                    f"DELETE FROM {table} WHERE task_id=?", (task_id,))
                counts[table] = cur.rowcount
            self._conn.execute(
                "UPDATE jobs SET result_task_id=NULL WHERE result_task_id=?",
                (task_id,))
            self._conn.execute("DELETE FROM tasks WHERE id=?", (task_id,))
            counts["jobs_unlinked"] = self._conn.execute(
                "SELECT changes() AS n").fetchone()["n"]
        return counts

    def delete_tasks(self, task_ids: list[str]) -> dict[str, int]:
        """Delete several tasks and their child rows atomically (used after archiving)."""
        counts = {"tasks": 0, "subtasks": 0, "attempts": 0, "events": 0,
                  "reflections": 0, "jobs_unlinked": 0}
        unique: list[str] = []
        for task_id in task_ids:
            text = str(task_id)
            if text and text not in unique:
                unique.append(text)
        with self._lock, self._conn:
            for task_id in unique:
                row = self._conn.execute(
                    "SELECT id FROM tasks WHERE id=?", (task_id,)).fetchone()
                if row is None:
                    continue
                for table in ("subtasks", "attempts", "events", "reflections"):
                    cur = self._conn.execute(
                        f"DELETE FROM {table} WHERE task_id=?", (task_id,))
                    counts[table] += cur.rowcount
                cur = self._conn.execute(
                    "UPDATE jobs SET result_task_id=NULL WHERE result_task_id=?", (task_id,))
                counts["jobs_unlinked"] += cur.rowcount
                cur = self._conn.execute("DELETE FROM tasks WHERE id=?", (task_id,))
                counts["tasks"] += cur.rowcount
        return counts

    def update_subtask(self, task_id: str, subtask_id: str, status: str,
                       result: dict[str, Any] | None = None,
                       error: str | None = None) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE subtasks SET status=?, result_json=?, error=? "
                "WHERE task_id=? AND subtask_id=?",
                (status, json.dumps(result) if result is not None else None,
                 error, task_id, subtask_id),
            )
            self._conn.execute("UPDATE tasks SET updated_at=? WHERE id=?", (utcnow(), task_id))

    def list_subtasks(self, task_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM subtasks WHERE task_id=? ORDER BY ordinal, subtask_id", (task_id,)
            ).fetchall()
        out = []
        for row in rows:
            item = dict(row)
            item["spec"] = json.loads(item["spec_json"])
            item["result"] = json.loads(item["result_json"]) if item["result_json"] else None
            out.append(item)
        return out

    def reset_subtasks(self, task_id: str, from_status: tuple[str, ...],
                       to_status: str = "pending") -> int:
        marks = ",".join("?" for _ in from_status)
        with self._lock, self._conn:
            cur = self._conn.execute(
                f"UPDATE subtasks SET status=?, error=NULL WHERE task_id=? "
                f"AND status IN ({marks})",
                (to_status, task_id, *from_status),
            )
            return cur.rowcount

    def sync_plan(self, task_id: str, plan: Plan,
                  reset_ids: tuple[str, ...] | list[str] = ()) -> None:
        """Persist a repaired plan: update specs, insert new subtasks, drop removed ones."""
        now = utcnow()
        keep = {sub.id for sub in plan.subtasks}
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT config_json FROM tasks WHERE id=?", (task_id,)).fetchone()
            config: dict[str, Any] = {}
            if row is not None:
                try:
                    loaded = json.loads(row["config_json"])
                except (TypeError, json.JSONDecodeError):
                    loaded = {}
                if isinstance(loaded, dict):
                    config = loaded
            config["plan_hash"] = plan_hash(plan)
            self._conn.execute(
                "UPDATE tasks SET plan_json=?, config_json=?, updated_at=? WHERE id=?",
                (json.dumps(plan.to_dict()), json.dumps(config), now, task_id))
            existing = {row["subtask_id"] for row in self._conn.execute(
                "SELECT subtask_id FROM subtasks WHERE task_id=?", (task_id,)).fetchall()}
            for index, sub in enumerate(plan.subtasks):
                ordinal = sub.ordinal if sub.ordinal else index
                if sub.id in existing:
                    self._conn.execute(
                        "UPDATE subtasks SET ordinal=?, spec_json=? "
                        "WHERE task_id=? AND subtask_id=?",
                        (ordinal, json.dumps(sub.to_dict()), task_id, sub.id))
                else:
                    self._conn.execute(
                        "INSERT INTO subtasks(task_id,subtask_id,ordinal,spec_json,status) "
                        "VALUES(?,?,?,?,?)",
                        (task_id, sub.id, ordinal, json.dumps(sub.to_dict()), "pending"))
            for sid in existing - keep:
                self._conn.execute(
                    "DELETE FROM subtasks WHERE task_id=? AND subtask_id=?", (task_id, sid))
            for sid in reset_ids:
                self._conn.execute(
                    "UPDATE subtasks SET status='pending', result_json=NULL, error=NULL "
                    "WHERE task_id=? AND subtask_id=?", (task_id, sid))

    # -------------------------------------------------------------- attempts
    def usage_summary(self, days: int | None = None) -> dict[str, Any]:
        """Aggregate recorded model attempts overall, per UTC day and per model."""
        if days is not None and int(days) < 1:
            raise ValueError("days must be >= 1")
        where = ""
        params: list[Any] = []
        if days is not None:
            cutoff = (datetime.now(timezone.utc) - timedelta(days=int(days) - 1)).strftime("%Y-%m-%d")
            where = " WHERE substr(created_at,1,10)>=?"
            params.append(cutoff)
        with self._lock:
            totals = self._conn.execute(
                "SELECT COUNT(*) AS attempts, COALESCE(SUM(prompt_tokens),0) AS prompt_tokens, "
                "COALESCE(SUM(completion_tokens),0) AS completion_tokens, "
                "COALESCE(SUM(cost_usd),0) AS cost_usd, "
                "COALESCE(SUM(latency_ms),0) AS latency_ms, "
                "COALESCE(SUM(verified),0) AS verified FROM attempts" + where, params).fetchone()
            by_day = self._conn.execute(
                "SELECT substr(created_at,1,10) AS day, COUNT(*) AS attempts, "
                "COALESCE(SUM(prompt_tokens),0) AS prompt_tokens, "
                "COALESCE(SUM(completion_tokens),0) AS completion_tokens, "
                "COALESCE(SUM(cost_usd),0) AS cost_usd FROM attempts" + where +
                " GROUP BY day ORDER BY day", params).fetchall()
            by_model = self._conn.execute(
                "SELECT model, COUNT(*) AS attempts, "
                "COALESCE(SUM(prompt_tokens),0) AS prompt_tokens, "
                "COALESCE(SUM(completion_tokens),0) AS completion_tokens, "
                "COALESCE(SUM(cost_usd),0) AS cost_usd FROM attempts" + where +
                " GROUP BY model ORDER BY attempts DESC, model", params).fetchall()
        prompt = int(totals["prompt_tokens"])
        completion = int(totals["completion_tokens"])
        return {
            "days": int(days) if days is not None else None,
            "attempts": int(totals["attempts"]),
            "verified_attempts": int(totals["verified"]),
            "prompt_tokens": prompt,
            "completion_tokens": completion,
            "total_tokens": prompt + completion,
            "cost_usd": round(float(totals["cost_usd"]), 8),
            "latency_ms": round(float(totals["latency_ms"]), 3),
            "by_day": [
                {"day": row["day"], "attempts": int(row["attempts"]),
                 "prompt_tokens": int(row["prompt_tokens"]),
                 "completion_tokens": int(row["completion_tokens"]),
                 "total_tokens": int(row["prompt_tokens"]) + int(row["completion_tokens"]),
                 "cost_usd": round(float(row["cost_usd"]), 8)}
                for row in by_day
            ],
            "by_model": [
                {"model": row["model"], "attempts": int(row["attempts"]),
                 "prompt_tokens": int(row["prompt_tokens"]),
                 "completion_tokens": int(row["completion_tokens"]),
                 "total_tokens": int(row["prompt_tokens"]) + int(row["completion_tokens"]),
                 "cost_usd": round(float(row["cost_usd"]), 8)}
                for row in by_model
            ],
        }

    def daily_cost_usd(self, day: str | None = None) -> float:
        """Sum recorded attempt cost for one UTC day (YYYY-MM-DD, default today)."""
        target = day or datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with self._lock:
            row = self._conn.execute(
                "SELECT COALESCE(SUM(cost_usd),0) AS cost FROM attempts "
                "WHERE substr(created_at,1,10)=?", (target,)).fetchone()
        return float(row["cost"])

    def add_attempt(self, *, task_id: str, subtask_id: str, role: str, model: str,
                    prompt_variant: str, attempt_no: int, prompt_tokens: int,
                    completion_tokens: int, cost_usd: float, latency_ms: float,
                    verified: bool, reward: float, error: str | None = None,
                    output_text: str | None = None, prompt_chars: int = 0,
                    completion_chars: int = 0,
                    estimator_version: str = "legacy-v0", seed: int = 0,
                    seed_origin: str = "unspecified") -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO attempts(task_id,subtask_id,role,model,prompt_variant,attempt_no,"
                "prompt_tokens,completion_tokens,cost_usd,latency_ms,verified,reward,error,"
                "output_text,prompt_chars,completion_chars,estimator_version,seed,seed_origin,"
                "created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (task_id, subtask_id, role, model, prompt_variant, attempt_no,
                 int(prompt_tokens), int(completion_tokens), float(cost_usd),
                 float(latency_ms), int(verified), float(reward),
                 (error or "")[:1500] or None,
                 output_text[:4000] if output_text is not None else None,
                 max(0, int(prompt_chars)), max(0, int(completion_chars)),
                 str(estimator_version or "legacy-v0")[:80], int(seed),
                 str(seed_origin or "unspecified")[:200], utcnow()),
            )

    def list_attempts(self, task_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM attempts WHERE task_id=? ORDER BY id", (task_id,)
            ).fetchall()
        return [dict(row) for row in rows]

    # ----------------------------------------------------------- result cache
    def get_cached_result(self, cache_key: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM result_cache WHERE cache_key=?", (str(cache_key),)).fetchone()
        return dict(row) if row is not None else None

    def put_cached_result(self, cache_key: str, *, subtask_kind: str, answer: str,
                          detail: str = "", agent: str = "", model: str = "",
                          prompt_variant: str = "", prompt_tokens: int = 0,
                          completion_tokens: int = 0) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO result_cache(cache_key,subtask_kind,answer,detail,"
                "agent,model,prompt_variant,prompt_tokens,completion_tokens,created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?)",
                (str(cache_key), str(subtask_kind), answer, detail or "", agent or "",
                 model or "", prompt_variant or "", max(0, int(prompt_tokens)),
                 max(0, int(completion_tokens)), utcnow()),
            )

    def merge_attempt_usage(self, task_id: str, base: Usage) -> Usage:
        """Recompute durable usage counters from attempts after a restart."""
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS calls, COALESCE(SUM(prompt_tokens),0) AS pt, "
                "COALESCE(SUM(completion_tokens),0) AS ct, COALESCE(SUM(cost_usd),0) AS cost, "
                "COALESCE(SUM(latency_ms),0) AS lat FROM attempts WHERE task_id=?",
                (task_id,),
            ).fetchone()
        merged = base.copy()
        merged.model_calls = int(row["calls"])
        merged.prompt_tokens = int(row["pt"])
        merged.completion_tokens = int(row["ct"])
        merged.cost_usd = float(row["cost"])
        merged.latency_ms = float(row["lat"])
        return merged

    # ---------------------------------------------------------------- events
    def add_event(self, task_id: str, event_type: str, data: dict[str, Any] | None = None) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO events(task_id,type,data_json,created_at) VALUES(?,?,?,?)",
                (task_id, event_type, json.dumps(data or {}), utcnow()),
            )

    def has_event(self, task_id: str, event_type: str) -> bool:
        """Return True when the task already has at least one event of this type."""
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM events WHERE task_id=? AND type=? LIMIT 1",
                (task_id, event_type),
            ).fetchone()
        return row is not None

    def list_events(self, task_id: str, limit: int = 500) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM events WHERE task_id=? ORDER BY id DESC LIMIT ?",
                (task_id, limit),
            ).fetchall()
        out = []
        for row in reversed(rows):
            item = dict(row)
            item["data"] = json.loads(item["data_json"])
            out.append(item)
        return out

    # ----------------------------------------------------- prompt/model stats
    def record_prompt_trial(self, role: str, variant: str, success: bool, reward: float) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO prompt_stats(role,variant,trials,successes,reward_sum,updated_at) "
                "VALUES(?,?,1,?,?,?) ON CONFLICT(role,variant) DO UPDATE SET "
                "trials=trials+1, successes=successes+excluded.successes, "
                "reward_sum=reward_sum+excluded.reward_sum, updated_at=excluded.updated_at",
                (role, variant, int(success), float(reward), utcnow()),
            )

    def get_prompt_stats(self, role: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            if role is None:
                rows = self._conn.execute(
                    "SELECT * FROM prompt_stats ORDER BY role, variant").fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM prompt_stats WHERE role=? ORDER BY variant", (role,)).fetchall()
        items = [dict(row) for row in rows]
        totals: dict[str, int] = {}
        for item in items:
            totals[item["role"]] = totals.get(item["role"], 0) + int(item.get("trials", 0) or 0)
        for item in items:
            trials = int(item.get("trials", 0) or 0)
            reward_sum = float(item.get("reward_sum", 0.0) or 0.0)
            mean = reward_sum / trials if trials > 0 else 0.0
            total = max(1, totals.get(item["role"], 0))
            if trials <= 0:
                ucb = mean
            else:
                ucb = mean + math.sqrt(2.0 * math.log(max(2, total)) / max(1, trials))
            item["mean_reward"] = round(mean, 6)
            item["success_rate"] = round(
                int(item.get("successes", 0) or 0) / trials, 6) if trials > 0 else 0.0
            item["ucb"] = ucb
            item["ucb_score"] = ucb
            item["ucb_value"] = ucb
        grouped: dict[str, list[dict[str, Any]]] = {}
        for item in items:
            grouped.setdefault(item["role"], []).append(item)
        for role_items in grouped.values():
            ordered = sorted(role_items, key=lambda x: (x["ucb"], x["variant"]),
                             reverse=True)
            for rank, item in enumerate(ordered, 1):
                item["rank"] = rank
        return items

    def record_model_trial(self, model: str, role: str, success: bool, cost_usd: float,
                           latency_ms: float) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO model_stats(model,role,trials,successes,total_cost,total_latency_ms,"
                "updated_at) VALUES(?,?,1,?,?,?,?) ON CONFLICT(model,role) DO UPDATE SET "
                "trials=trials+1, successes=successes+excluded.successes, "
                "total_cost=total_cost+excluded.total_cost, "
                "total_latency_ms=total_latency_ms+excluded.total_latency_ms, "
                "updated_at=excluded.updated_at",
                (model, role, int(success), float(cost_usd), float(latency_ms), utcnow()),
            )

    def get_model_stats(self, role: str | None = None) -> list[dict[str, Any]]:
        from .benchmarks import bootstrap_ci

        with self._lock:
            if role is None:
                rows = self._conn.execute("SELECT * FROM model_stats ORDER BY model, role").fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM model_stats WHERE role=? ORDER BY model", (role,)).fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            trials = int(item.get("trials", 0))
            successes = int(item.get("successes", 0))
            item["success_rate"] = round(successes / trials, 4) if trials > 0 else 0.0
            values = [1.0] * max(0, successes) + [0.0] * max(0, trials - successes)
            seed = int(hashlib.sha1(
                f"{item.get('model', '')}|{item.get('role', '')}".encode("utf-8")
            ).hexdigest()[:8], 16)
            ci = bootstrap_ci(values, resamples=1000, seed=seed)
            item["ci95_low"], item["ci95_high"] = ci[0], ci[1]
            out.append(item)
        return out

    # ---------------------------------------------------------------- memory
    def record_error_pattern(self, signature: str, kind: str, example: str) -> int:
        now = utcnow()
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO error_patterns(signature,kind,occurrences,first_seen,last_seen,"
                "example) VALUES(?,?,1,?,?,?) ON CONFLICT(signature) DO UPDATE SET "
                "occurrences=occurrences+1, last_seen=excluded.last_seen, "
                "example=excluded.example",
                (signature, kind, now, now, example[:500]),
            )
            row = self._conn.execute(
                "SELECT occurrences FROM error_patterns WHERE signature=?", (signature,)
            ).fetchone()
        return int(row["occurrences"])

    def set_error_fix(self, signature: str, fix_hint: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE error_patterns SET fix_hint=? WHERE signature=?",
                (fix_hint[:500], signature),
            )

    def add_reflection(self, task_id: str | None, kind: str, signature: str, lesson: str,
                       resolution: str | None = None) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO reflections(task_id,subtask_kind,error_signature,lesson,resolution,"
                "created_at) VALUES(?,?,?,?,?,?)",
                (task_id, kind, signature, lesson[:1000], resolution, utcnow()),
            )

    def list_reflections(self, kind: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            if kind:
                rows = self._conn.execute(
                    "SELECT * FROM reflections WHERE subtask_kind=? ORDER BY id DESC LIMIT ?",
                    (kind, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM reflections ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in rows]

    def list_error_patterns(self, kind: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            if kind:
                rows = self._conn.execute(
                    "SELECT * FROM error_patterns WHERE kind=? ORDER BY occurrences DESC, "
                    "last_seen DESC", (kind,)).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM error_patterns ORDER BY occurrences DESC, last_seen DESC"
                ).fetchall()
        return [dict(row) for row in rows]

    def cluster_error_patterns(self, kind: str | None = None) -> list[dict[str, Any]]:
        """Group similar error signatures by a normalised cluster key.

        Signatures that normalise to the same key (case, digits and punctuation
        collapsed) are merged so duplicate failure patterns can be reviewed together.
        """
        rows = self.list_error_patterns(kind=kind)
        clusters: dict[str, list[str]] = {}
        for row in rows:
            signature = str(row.get("signature") or "")
            example = str(row.get("example") or "")
            normalised = re.sub(r"\b\d+(?:\.\d+)?\b", "N", (signature + " " + example).lower())
            normalised = re.sub(r"[^a-z0-9: ]", " ", normalised)
            normalised = re.sub(r"\s+", " ", normalised).strip()
            key = " ".join(normalised.split()[:6]) or signature
            clusters.setdefault(key, []).append(signature)
        return [
            {"cluster": key, "signatures": sorted(set(value)), "count": len(set(value))}
            for key, value in sorted(clusters.items())
        ]

    def record_lesson_outcomes(self, keys: list[str], kind: str, success: bool) -> None:
        """Track whether injected lessons were followed by a verified attempt."""
        if not keys:
            return
        now = utcnow()
        with self._lock, self._conn:
            for key in keys:
                self._conn.execute(
                    "INSERT INTO lesson_stats(lesson_key,kind,injections,successes,last_used) "
                    "VALUES(?,?,1,?,?) ON CONFLICT(lesson_key) DO UPDATE SET "
                    "injections=injections+1, successes=successes+excluded.successes, "
                    "last_used=excluded.last_used",
                    (key, kind, int(success), now),
                )

    def get_lesson_stats(self, kind: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            if kind:
                rows = self._conn.execute(
                    "SELECT * FROM lesson_stats WHERE kind=? ORDER BY lesson_key", (kind,)
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM lesson_stats ORDER BY kind, lesson_key").fetchall()
        return [dict(row) for row in rows]

    def lessons_with_keys(self, kind: str, limit: int = 3, *, half_life_days: float = 7.0,
                          now: datetime | None = None,
                          query: str = "") -> list[tuple[str, str]]:
        """Return (key, text) lessons ranked by decayed usefulness, then recency.

        Resolved lessons are scored with Laplace smoothing on verified outcomes after
        injection, multiplied by an exponential recency factor (half-life ``half_life_days``).
        Old lessons therefore lose against fresh successful lessons. Lessons injected at
        least three times with a success rate below 20% are retired. Non-empty ``query``
        text adds a lexical bonus for lessons that contain its words.
        """
        fetch_limit = max(12, limit * 4)
        reference = now or datetime.now(timezone.utc)
        with self._lock:
            resolved = self._conn.execute(
                "SELECT r.id, r.error_signature, r.lesson, r.resolution, r.created_at, "
                "s.last_used AS last_used, "
                "COALESCE(s.injections, 0) AS injections, COALESCE(s.successes, 0) AS successes "
                "FROM reflections r LEFT JOIN lesson_stats s "
                "ON s.lesson_key = 'r:' || r.id "
                "WHERE r.subtask_kind=? AND r.resolution IS NOT NULL "
                "ORDER BY r.id DESC LIMIT ?", (kind, fetch_limit),
            ).fetchall()
            patterns = self._conn.execute(
                "SELECT signature, occurrences, example, fix_hint FROM error_patterns "
                "WHERE kind=? ORDER BY occurrences DESC, last_seen DESC LIMIT ?",
                (kind, fetch_limit),
            ).fetchall()
        terms = _query_terms(query)
        resolved_entries: list[tuple[float, int, str, str]] = []
        seen_signatures: set[str] = set()
        retired_signatures: set[str] = set()
        for row in resolved:
            signature = row["error_signature"]
            if signature in seen_signatures:
                continue
            seen_signatures.add(signature)
            injections = int(row["injections"])
            successes = int(row["successes"])
            if injections >= 3 and successes / injections < 0.2:
                retired_signatures.add(signature)
                continue
            usefulness = (successes + 1.0) / (injections + 2.0)
            stamp = row["last_used"] if injections > 0 and row["last_used"] else row["created_at"]
            age_days = 0.0
            if stamp:
                try:
                    seen = datetime.fromisoformat(str(stamp))
                    if seen.tzinfo is None:
                        seen = seen.replace(tzinfo=timezone.utc)
                    age_days = max(0.0, (reference - seen).total_seconds() / 86400.0)
                except ValueError:
                    age_days = 0.0
            if half_life_days and half_life_days > 0:
                usefulness *= 0.5 ** (age_days / float(half_life_days))
            key = f"r:{row['id']}"
            text = (f"Pitfall [{signature}]: {row['lesson']} "
                    f"Fix: {row['resolution']}")[:400]
            score = usefulness + _lexical_bonus(text, terms)
            resolved_entries.append((score, int(row["id"]), key, text))
        resolved_entries.sort(key=lambda item: (item[0], item[1]), reverse=True)
        pattern_entries: list[tuple[float, int, str, str]] = []
        for index, row in enumerate(patterns):
            if row["signature"] in seen_signatures or row["signature"] in retired_signatures:
                continue
            seen_signatures.add(row["signature"])
            key = f"p:{row['signature']}"
            if row["fix_hint"]:
                text = (f"Pitfall [{row['signature']}]: {row['example'][:160]} "
                        f"Fix: {row['fix_hint']}")[:400]
            else:
                text = (f"Pitfall [{row['signature']}] seen {row['occurrences']}x: "
                        f"{row['example'][:180]}")[:400]
            score = float(row["occurrences"]) + _lexical_bonus(text, terms)
            pattern_entries.append((score, -index, key, text))
        pattern_entries.sort(key=lambda item: (item[0], item[1]), reverse=True)
        if not terms:
            ordered = [(key, text) for _, _, key, text in resolved_entries]
            ordered.extend((key, text) for _, _, key, text in pattern_entries)
        else:
            combined: list[tuple[float, int, int, str, str]] = []
            for score, row_id, key, text in resolved_entries:
                combined.append((score, 0, row_id, key, text))
            for score, order, key, text in pattern_entries:
                combined.append((score, 1, order, key, text))
            combined.sort(key=lambda item: (item[0], -item[1], item[2]), reverse=True)
            ordered = [(key, text) for _, _, _, key, text in combined]
        return ordered[:limit]

    def lessons_for(self, kind: str, limit: int = 3, *, half_life_days: float = 7.0,
                    now: datetime | None = None, query: str = "") -> list[str]:
        """Return compact, bounded lessons for prompts ranked by decayed usefulness."""
        return [text for _, text in self.lessons_with_keys(
            kind, limit=limit, half_life_days=half_life_days, now=now, query=query)]

    def export_memory(self) -> dict[str, Any]:
        """Return error patterns and reflection lessons as one JSON-safe snapshot."""
        with self._lock:
            patterns = [dict(row) for row in self._conn.execute(
                "SELECT signature,kind,occurrences,first_seen,last_seen,example,fix_hint "
                "FROM error_patterns ORDER BY signature")]
            reflections = [dict(row) for row in self._conn.execute(
                "SELECT task_id,subtask_kind,error_signature,lesson,resolution,created_at "
                "FROM reflections ORDER BY id")]
        return {"version": 1, "error_patterns": patterns, "reflections": reflections}

    def import_memory(self, data: dict[str, Any]) -> dict[str, int]:
        """Merge a version-1 memory snapshot atomically without duplicating entries."""
        if not isinstance(data, dict) or data.get("version") != 1:
            raise ValueError("memory export must be a JSON object with version 1")
        patterns = data.get("error_patterns", [])
        reflections = data.get("reflections", [])
        if not isinstance(patterns, list) or not isinstance(reflections, list):
            raise ValueError("memory export needs 'error_patterns' and 'reflections' lists")
        added_patterns = added_reflections = 0
        skipped_patterns = skipped_reflections = 0
        with self._lock, self._conn:
            for index, item in enumerate(patterns):
                if not isinstance(item, dict):
                    raise ValueError(f"error_patterns[{index}] must be an object")
                signature = str(item.get("signature", "")).strip()
                kind = str(item.get("kind", "")).strip()
                example = str(item.get("example", "")).strip()[:500]
                if not signature or not kind or not example:
                    raise ValueError(
                        f"error_patterns[{index}] needs signature, kind and example")
                try:
                    occurrences = int(item.get("occurrences", 1))
                except (TypeError, ValueError) as exc:
                    raise ValueError(
                        f"error_patterns[{index}] occurrences must be an integer") from exc
                if occurrences < 1:
                    raise ValueError(f"error_patterns[{index}] occurrences must be >= 1")
                first_seen = str(item.get("first_seen", "")).strip()
                if not first_seen:
                    raise ValueError(f"error_patterns[{index}] needs first_seen")
                last_seen = str(item.get("last_seen", "")).strip() or first_seen
                fix_hint = item.get("fix_hint")
                if fix_hint is not None:
                    if not isinstance(fix_hint, str):
                        raise ValueError(f"error_patterns[{index}] fix_hint must be a string")
                    fix_hint = fix_hint.strip()[:500] or None
                exists = self._conn.execute(
                    "SELECT 1 FROM error_patterns WHERE signature=?", (signature,)).fetchone()
                if exists:
                    skipped_patterns += 1
                    continue
                self._conn.execute(
                    "INSERT INTO error_patterns(signature,kind,occurrences,first_seen,"
                    "last_seen,example,fix_hint) VALUES(?,?,?,?,?,?,?)",
                    (signature, kind, occurrences, first_seen, last_seen, example, fix_hint))
                added_patterns += 1
            for index, item in enumerate(reflections):
                if not isinstance(item, dict):
                    raise ValueError(f"reflections[{index}] must be an object")
                kind = str(item.get("subtask_kind", "")).strip()
                signature = str(item.get("error_signature", "")).strip()
                lesson = str(item.get("lesson", "")).strip()[:1000]
                if not kind or not signature or not lesson:
                    raise ValueError(
                        f"reflections[{index}] needs subtask_kind, error_signature and lesson")
                task_id = item.get("task_id")
                if task_id is not None and not isinstance(task_id, str):
                    raise ValueError(f"reflections[{index}] task_id must be a string or null")
                resolution = item.get("resolution")
                if resolution is not None:
                    if not isinstance(resolution, str):
                        raise ValueError(
                            f"reflections[{index}] resolution must be a string or null")
                    resolution = resolution.strip()[:1000] or None
                created_at = str(item.get("created_at", "")).strip()
                if not created_at:
                    raise ValueError(f"reflections[{index}] needs created_at")
                exists = self._conn.execute(
                    "SELECT 1 FROM reflections WHERE task_id IS ? AND subtask_kind=? "
                    "AND error_signature=? AND lesson=? AND resolution IS ? AND created_at=?",
                    (task_id, kind, signature, lesson, resolution, created_at)).fetchone()
                if exists:
                    skipped_reflections += 1
                    continue
                self._conn.execute(
                    "INSERT INTO reflections(task_id,subtask_kind,error_signature,lesson,"
                    "resolution,created_at) VALUES(?,?,?,?,?,?)",
                    (task_id, kind, signature, lesson, resolution, created_at))
                added_reflections += 1
        return {"error_patterns": added_patterns, "reflections": added_reflections,
                "skipped_error_patterns": skipped_patterns,
                "skipped_reflections": skipped_reflections}

    # ------------------------------------------------------------- knowledge
    @staticmethod
    def normalize_tags(tags: Any) -> list[str]:
        if tags is None:
            return []
        raw = tags.split(",") if isinstance(tags, str) else list(tags)
        out: list[str] = []
        for item in raw:
            for part in str(item).split(","):
                clean = part.strip().lower()[:50]
                if clean and clean not in out:
                    out.append(clean)
        return out[:20]

    @staticmethod
    def _knowledge_row(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        try:
            tags = json.loads(item.get("tags") or "[]")
        except json.JSONDecodeError:
            tags = []
        item["tags"] = tags if isinstance(tags, list) else []
        return item

    def remember_knowledge(self, kind: str, key: str, content: str, source: str = "agentlab",
                           confidence: float = 0.5, tags: Any = None) -> None:
        if len(content) > MAX_KNOWLEDGE_CONTENT_CHARS:
            raise ValueError(
                f"knowledge content exceeds {MAX_KNOWLEDGE_CONTENT_CHARS} characters")
        now = utcnow()
        clean_key = key[:200]
        clean_content = content
        clean_source = source[:200]
        tag_list = self.normalize_tags(tags) if tags is not None else None
        with self._lock, self._conn:
            existing = self._conn.execute(
                "SELECT content, tags FROM knowledge WHERE kind=? AND key=?",
                (kind, clean_key)).fetchone()
            if existing is not None and existing["content"] != clean_content:
                self._conn.execute(
                    "INSERT INTO knowledge_conflicts(kind,key,old_content,new_content,source,"
                    "created_at) VALUES(?,?,?,?,?,?)",
                    (kind, clean_key, existing["content"][:1000], clean_content[:1000],
                     clean_source, now))
            if existing is None:
                self._conn.execute(
                    "INSERT INTO knowledge(kind,key,content,source,confidence,uses,tags,"
                    "created_at,updated_at) VALUES(?,?,?,?,?,0,?,?,?)",
                    (kind, clean_key, clean_content, clean_source, float(confidence),
                     json.dumps(tag_list or []), now, now))
            elif tag_list is None:
                self._conn.execute(
                    "UPDATE knowledge SET content=?, source=?, confidence=?, updated_at=? "
                    "WHERE kind=? AND key=?",
                    (clean_content, clean_source, float(confidence), now, kind, clean_key))
            else:
                self._conn.execute(
                    "UPDATE knowledge SET content=?, source=?, confidence=?, tags=?, "
                    "updated_at=? WHERE kind=? AND key=?",
                    (clean_content, clean_source, float(confidence), json.dumps(tag_list),
                     now, kind, clean_key))

    def list_knowledge(self, kind: str | None = None, limit: int = 50,
                       min_confidence: float = 0.0,
                       tag: str | None = None) -> list[dict[str, Any]]:
        threshold = float(min_confidence)
        if not 0.0 <= threshold <= 1.0:
            raise ValueError("min_confidence must be between 0 and 1")
        clauses: list[str] = []
        params: list[Any] = []
        if kind:
            clauses.append("kind=?")
            params.append(kind)
        if threshold > 0.0:
            clauses.append("confidence>=?")
            params.append(threshold)
        sql = "SELECT * FROM knowledge"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY updated_at DESC, id DESC LIMIT ?"
        clean_tag = tag.strip().lower() if tag else None
        params.append(max(int(limit) * 20, 1000) if clean_tag else int(limit))
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        items = [self._knowledge_row(row) for row in rows]
        if clean_tag:
            items = [row for row in items if clean_tag in row["tags"]]
        return items[:int(limit)]

    def search_knowledge(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        terms = [t for t in "".join(c.lower() if c.isalnum() else " " for c in query).split()
                 if len(t) >= 2]
        rows = self.list_knowledge(limit=500)
        scored: list[tuple[float, dict[str, Any]]] = []
        for row in rows:
            haystack = (row["key"] + " " + row["content"] + " "
                        + " ".join(row.get("tags", []))).lower()
            score = sum(haystack.count(term) for term in terms)
            if terms and score == 0:
                continue
            scored.append((score + 0.01 * float(row["confidence"]), row))
        scored.sort(key=lambda item: (item[0], item[1]["updated_at"]), reverse=True)
        hits = [row for _, row in scored[:limit]]
        if hits:
            with self._lock, self._conn:
                for row in hits:
                    self._conn.execute("UPDATE knowledge SET uses=uses+1 WHERE id=?", (row["id"],))
        return hits

    def delete_knowledge(self, kind: str, key: str, reason: str) -> bool:
        """Delete a knowledge item and audit the reason and key in the event log."""
        clean_kind = str(kind).strip()
        clean_key = str(key).strip()
        clean_reason = str(reason).strip()
        if not clean_kind or not clean_key:
            raise ValueError("kind and key must not be empty")
        if not clean_reason:
            raise ValueError("reason must not be empty")
        with self._lock, self._conn:
            cur = self._conn.execute(
                "DELETE FROM knowledge WHERE kind=? AND key=?", (clean_kind, clean_key))
            if cur.rowcount == 0:
                return False
            self._conn.execute(
                "INSERT INTO events(task_id,type,data_json,created_at) VALUES(?,?,?,?)",
                ("knowledge", "knowledge_deleted", json.dumps({
                    "kind": clean_kind, "key": clean_key, "reason": clean_reason[:500],
                }, ensure_ascii=False), utcnow()))
        return True

    def list_knowledge_conflicts(self, kind: str | None = None,
                                 limit: int = 100) -> list[dict[str, Any]]:
        sql = "SELECT * FROM knowledge_conflicts"
        params: list[Any] = []
        if kind:
            sql += " WHERE kind=?"
            params.append(kind)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(int(limit))
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    def list_knowledge_audit(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT data_json, created_at FROM events WHERE type='knowledge_deleted' "
                "ORDER BY id DESC LIMIT ?", (int(limit),)).fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            try:
                data = json.loads(row["data_json"])
            except json.JSONDecodeError:
                data = {}
            out.append({"kind": data.get("kind"), "key": data.get("key"),
                        "reason": data.get("reason"), "created_at": row["created_at"]})
        return out

    def _repair_event_rows(self) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(
                "SELECT e.data_json AS data_json, t.status AS status FROM events e "
                "LEFT JOIN tasks t ON t.id = e.task_id WHERE e.type='plan_repaired'"
            ).fetchall()

    @staticmethod
    def _repair_event_data(row: sqlite3.Row) -> dict[str, Any]:
        try:
            data = json.loads(row["data_json"])
        except json.JSONDecodeError:
            data = {}
        return data if isinstance(data, dict) else {}

    def repair_strategy_stats(self) -> list[dict[str, Any]]:
        """Count plan repair events and successful repairs per strategy."""
        stats: dict[str, dict[str, Any]] = {}
        for row in self._repair_event_rows():
            data = self._repair_event_data(row)
            strategy = str(data.get("strategy") or "unknown")
            entry = stats.setdefault(strategy, {
                "strategy": strategy, "repairs": 0, "successes": 0, "success_rate": 0.0})
            entry["repairs"] += 1
            if row["status"] == "completed":
                entry["successes"] += 1
        for entry in stats.values():
            entry["success_rate"] = round(entry["successes"] / entry["repairs"], 3)
        return sorted(stats.values(), key=lambda item: (-item["repairs"], item["strategy"]))

    def repair_signature_stats(self) -> list[dict[str, Any]]:
        """Count plan repairs and successes per failure signature and strategy."""
        stats: dict[tuple[str, str], dict[str, Any]] = {}
        for row in self._repair_event_rows():
            data = self._repair_event_data(row)
            signature = str(data.get("signature") or "unknown")
            strategy = str(data.get("strategy") or "unknown")
            entry = stats.setdefault((signature, strategy), {
                "signature": signature, "strategy": strategy,
                "repairs": 0, "successes": 0, "success_rate": 0.0,
            })
            entry["repairs"] += 1
            if row["status"] == "completed":
                entry["successes"] += 1
        for entry in stats.values():
            entry["success_rate"] = round(entry["successes"] / entry["repairs"], 3)
        return sorted(stats.values(),
                      key=lambda item: (-item["repairs"], item["signature"], item["strategy"]))

    # ----------------------------------------------------------- experiments
    def add_experiment(self, *, name: str, candidate: dict[str, Any],
                       baseline_policy: dict[str, Any], baseline_metrics: dict[str, Any],
                       candidate_metrics: dict[str, Any] | None, adopted: bool, reason: str) -> int:
        with self._lock, self._conn:
            cur = self._conn.execute(
                "INSERT INTO experiments(name,candidate_json,baseline_json,"
                "baseline_metrics_json,candidate_metrics_json,adopted,reason,created_at) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (name, json.dumps(candidate), json.dumps(baseline_policy),
                 json.dumps(baseline_metrics), json.dumps(candidate_metrics or {}),
                 int(adopted), reason[:500], utcnow()),
            )
            return int(cur.lastrowid)

    # ------------------------------------------------------------ job queue
    @staticmethod
    def _clean_priority(priority: Any) -> int:
        if isinstance(priority, bool) or not isinstance(priority, int):
            raise ValueError("priority must be an integer")
        if not -10000 <= priority <= 10000:
            raise ValueError("priority must be between -10000 and 10000")
        return int(priority)

    def _add_job_event_locked(self, job_id: int, event_type: str,
                              data: dict[str, Any] | None = None) -> None:
        self._conn.execute(
            "INSERT INTO job_events(job_id,event_type,data_json,created_at) "
            "VALUES(?,?,?,?)",
            (int(job_id), event_type, json.dumps(data or {}, sort_keys=True), utcnow()))

    def add_job_event(self, job_id: int, event_type: str,
                      data: dict[str, Any] | None = None) -> None:
        """Append one forensic event to a job timeline."""
        with self._lock, self._conn:
            self._add_job_event_locked(job_id, event_type, data)

    def list_job_events(self, job_id: int, limit: int = 500) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM job_events WHERE job_id=? ORDER BY id LIMIT ?",
                (int(job_id), int(limit))).fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["data"] = json.loads(item.pop("data_json"))
            out.append(item)
        return out

    def enqueue_job(self, kind: str, payload: dict[str, Any], *, dedupe: bool = False,
                    label: str | None = None, scheduled_at: float | None = None,
                    priority: int = 0) -> int:
        if kind not in ("run", "resume"):
            raise ValueError("job kind must be 'run' or 'resume'")
        clean_schedule = self._clean_schedule(scheduled_at)
        clean_priority = self._clean_priority(priority)
        now = utcnow()
        payload_json = json.dumps(payload, sort_keys=True)
        clean_label = (str(label).strip()[:100] or None) if label is not None else None
        with self._lock:
            if not dedupe:
                with self._conn:
                    cur = self._conn.execute(
                        "INSERT INTO jobs(kind,payload_json,status,label,created_at,updated_at,"
                        "scheduled_at,priority) VALUES(?,?,'queued',?,?,?,?,?)",
                        (kind, payload_json, clean_label, now, now, clean_schedule,
                         clean_priority))
                    job_id = int(cur.lastrowid)
                    self._add_job_event_locked(job_id, "enqueued", {
                        "kind": kind, "priority": clean_priority,
                        "scheduled_at": clean_schedule, "label": clean_label,
                    })
                    return job_id
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                row = self._conn.execute(
                    "SELECT id FROM jobs WHERE kind=? AND payload_json=? "
                    "AND status IN ('queued','running') ORDER BY id LIMIT 1",
                    (kind, payload_json)).fetchone()
                if row is not None:
                    self._conn.commit()
                    return int(row["id"])
                cur = self._conn.execute(
                    "INSERT INTO jobs(kind,payload_json,status,label,created_at,updated_at,"
                    "scheduled_at,priority) VALUES(?,?,'queued',?,?,?,?,?)",
                    (kind, payload_json, clean_label, now, now, clean_schedule,
                     clean_priority))
                job_id = int(cur.lastrowid)
                self._add_job_event_locked(job_id, "enqueued", {
                    "kind": kind, "priority": clean_priority,
                    "scheduled_at": clean_schedule, "label": clean_label,
                })
                self._conn.commit()
                return job_id
            except BaseException:
                self._conn.rollback()
                raise

    @staticmethod
    def _clean_schedule(scheduled_at: float | None) -> float | None:
        if scheduled_at is None:
            return None
        value = float(scheduled_at)
        if not math.isfinite(value) or value < 0:
            raise ValueError("scheduled_at must be a finite non-negative epoch")
        return value

    def enqueue_batch(self, items: list[dict[str, Any]], *,
                      scheduled_at: float | None = None,
                      priority: int = 0) -> dict[str, Any]:
        """Enqueue run jobs with active-duplicate deduplication; one result id per item."""
        clean_schedule = self._clean_schedule(scheduled_at)
        default_priority = self._clean_priority(priority)
        job_ids: list[int] = []
        created = 0
        deduped = 0
        for item in items:
            goal = str(item.get("goal", "")).strip()
            if not goal:
                raise ValueError("batch item needs a non-empty goal")
            label = item.get("label")
            clean_label = (str(label).strip()[:100] or None) if label is not None else None
            item_priority = self._clean_priority(item.get("priority", default_priority))
            payload = {"goal": goal}
            payload_json = json.dumps(payload, sort_keys=True)
            now = utcnow()
            with self._lock:
                self._conn.execute("BEGIN IMMEDIATE")
                try:
                    row = self._conn.execute(
                        "SELECT id FROM jobs WHERE kind='run' AND payload_json=? "
                        "AND status IN ('queued','running') ORDER BY id LIMIT 1",
                        (payload_json,)).fetchone()
                    if row is not None:
                        job_id = int(row["id"])
                        deduped += 1
                    else:
                        cur = self._conn.execute(
                            "INSERT INTO jobs(kind,payload_json,status,label,created_at,updated_at,"
                            "scheduled_at,priority) VALUES('run',?,'queued',?,?,?,?,?)",
                            (payload_json, clean_label, now, now, clean_schedule,
                             item_priority))
                        job_id = int(cur.lastrowid)
                        self._add_job_event_locked(job_id, "enqueued", {
                            "kind": "run", "priority": item_priority,
                            "scheduled_at": clean_schedule, "label": clean_label,
                        })
                        created += 1
                    self._conn.commit()
                except BaseException:
                    self._conn.rollback()
                    raise
            job_ids.append(job_id)
        return {"job_ids": job_ids, "created": created, "deduped": deduped}

    def schedule_job(self, job_id: int, at_epoch: float) -> dict[str, Any]:
        """Move a queued job's earliest claim time; the job stays queued until then."""
        clean_schedule = self._clean_schedule(at_epoch)
        if clean_schedule is None:
            raise ValueError("scheduled time is required")
        job = self.get_job(job_id)
        if job is None:
            raise ValueError(f"unknown job: {job_id}")
        if job["status"] != "queued":
            raise ValueError(
                f"job {job_id} has status {job['status']!r}; only queued jobs can be scheduled")
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE jobs SET scheduled_at=?, updated_at=? WHERE id=? AND status='queued'",
                (clean_schedule, utcnow(), int(job_id)))
        return self.get_job(job_id) or job

    def save_template(self, name: str, template: str) -> dict[str, Any]:
        """Create or replace a named prompt template and return the stored row."""
        clean_name = validate_template_name(name)
        if not isinstance(template, str) or not template.strip():
            raise ValueError("template must not be empty")
        if len(template) > MAX_TEMPLATE_CHARS:
            raise ValueError(f"template exceeds {MAX_TEMPLATE_CHARS} characters")
        now = utcnow()
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO templates(name,template,created_at,updated_at) VALUES(?,?,?,?) "
                "ON CONFLICT(name) DO UPDATE SET template=excluded.template, "
                "updated_at=excluded.updated_at",
                (clean_name, template, now, now))
        row = self.get_template(clean_name)
        if row is None:
            raise RuntimeError(f"template was not stored: {clean_name}")
        return row

    def get_template(self, name: str) -> dict[str, Any] | None:
        clean_name = validate_template_name(name)
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM templates WHERE name=?", (clean_name,)).fetchone()
        return dict(row) if row is not None else None

    def list_templates(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM templates ORDER BY name").fetchall()
        return [dict(row) for row in rows]

    def delete_template(self, name: str) -> bool:
        clean_name = validate_template_name(name)
        with self._lock, self._conn:
            cur = self._conn.execute("DELETE FROM templates WHERE name=?", (clean_name,))
            return cur.rowcount == 1

    def _job_row(self, row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["payload"] = json.loads(item.pop("payload_json"))
        return item

    def next_queued_job(self, now: float | None = None) -> dict[str, Any] | None:
        now_epoch = time.time() if now is None else float(now)
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM jobs WHERE status='queued' "
                "AND (scheduled_at IS NULL OR scheduled_at <= ?) "
                "ORDER BY priority DESC, id ASC LIMIT 1",
                (now_epoch,)).fetchone()
        return self._job_row(row) if row else None

    def _reclaim_expired_locked(self, now_epoch: float, stamp: str,
                                reclaimed_by: str | None) -> tuple[int, int]:
        """Move expired running jobs back to queued/cancelled and log reclaim events."""
        expired = self._conn.execute(
            "SELECT * FROM jobs WHERE status='running' AND (lease_expires_at IS NULL "
            "OR lease_expires_at < ?)", (now_epoch,)).fetchall()
        requeued = 0
        cancelled = 0
        for row in expired:
            outcome = "cancelled" if row["cancel_requested"] else "queued"
            if outcome == "cancelled":
                cancelled += 1
            else:
                requeued += 1
            self._add_job_event_locked(row["id"], "reclaimed", {
                "previous_owner": row["lease_owner"],
                "lease_expires_at": row["lease_expires_at"],
                "attempts": row["attempts"],
                "outcome": outcome,
                "reclaimed_by": reclaimed_by,
                "reason": "expired lease",
            })
        if cancelled:
            self._conn.execute(
                "UPDATE jobs SET status='cancelled', error='cancelled by user', "
                "lease_owner=NULL, lease_expires_at=NULL, cancel_requested=0, updated_at=? "
                "WHERE status='running' AND cancel_requested=1 AND "
                "(lease_expires_at IS NULL OR lease_expires_at < ?)", (stamp, now_epoch))
        if requeued:
            self._conn.execute(
                "UPDATE jobs SET status='queued', lease_owner=NULL, lease_expires_at=NULL, "
                "updated_at=? WHERE status='running' AND (lease_expires_at IS NULL "
                "OR lease_expires_at < ?)", (stamp, now_epoch))
        return requeued, cancelled

    def claim_next_job(self, owner: str, lease_seconds: float = DEFAULT_JOB_LEASE_SECONDS,
                       now: float | None = None) -> dict[str, Any] | None:
        """Atomically reclaim expired leases and claim the highest-priority FIFO job.

        The lease is a time-based ownership token: only the worker holding the current
        ``lease_owner`` may heartbeat or finish the job. A worker that dies without
        releasing the job loses it after ``lease_seconds`` and another worker can claim
        it again (attempt count is incremented for auditing).
        """
        if not owner or not str(owner).strip():
            raise ValueError("lease owner must not be empty")
        if float(lease_seconds) <= 0:
            raise ValueError("lease_seconds must be positive")
        now_epoch = time.time() if now is None else float(now)
        stamp = utcnow()
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                self._reclaim_expired_locked(now_epoch, stamp, reclaimed_by=owner)
                row = self._conn.execute(
                    "SELECT * FROM jobs WHERE status='queued' "
                    "AND (scheduled_at IS NULL OR scheduled_at <= ?) "
                    "ORDER BY priority DESC, id ASC LIMIT 1",
                    (now_epoch,)).fetchone()
                if row is None:
                    self._conn.commit()
                    return None
                expires = now_epoch + float(lease_seconds)
                cur = self._conn.execute(
                    "UPDATE jobs SET status='running', lease_owner=?, lease_expires_at=?, "
                    "attempts=attempts+1, cancel_requested=0, heartbeat_failures=0, "
                    "updated_at=? WHERE id=? AND status='queued'",
                    (owner, expires, stamp, row["id"]))
                if cur.rowcount != 1:
                    self._conn.rollback()
                    return None
                self._add_job_event_locked(int(row["id"]), "claimed", {
                    "owner": owner,
                    "attempt": int(row["attempts"]) + 1,
                    "lease_expires_at": expires,
                    "priority": int(row["priority"]),
                })
                claimed = self._conn.execute(
                    "SELECT * FROM jobs WHERE id=?", (row["id"],)).fetchone()
                self._conn.commit()
            except BaseException:
                self._conn.rollback()
                raise
        return self._job_row(claimed)

    def heartbeat_job(self, job_id: int, owner: str,
                      lease_seconds: float = DEFAULT_JOB_LEASE_SECONDS,
                      now: float | None = None) -> bool:
        """Renew the lease of a running job; returns False if the owner is stale."""
        if float(lease_seconds) <= 0:
            raise ValueError("lease_seconds must be positive")
        now_epoch = time.time() if now is None else float(now)
        expires = now_epoch + float(lease_seconds)
        with self._lock, self._conn:
            cur = self._conn.execute(
                "UPDATE jobs SET lease_expires_at=?, heartbeat_failures=0, updated_at=? "
                "WHERE id=? AND status='running' AND lease_owner=?",
                (expires, utcnow(), int(job_id), owner))
            if cur.rowcount == 1:
                self._add_job_event_locked(int(job_id), "heartbeat", {
                    "owner": owner, "lease_expires_at": expires,
                })
                return True
            return False

    def record_heartbeat_failure(self, job_id: int, owner: str,
                                 error: str | None = None) -> dict[str, Any]:
        """Count a heartbeat failure without reclaiming or losing the job."""
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT status, lease_owner, heartbeat_failures FROM jobs WHERE id=?",
                (int(job_id),)).fetchone()
            if row is None or row["status"] != "running" or row["lease_owner"] != owner:
                return {"ok": False, "lost": True, "heartbeat_failures": 0,
                        "warning": False}
            count = int(row["heartbeat_failures"]) + 1
            self._conn.execute(
                "UPDATE jobs SET heartbeat_failures=?, updated_at=? WHERE id=?",
                (count, utcnow(), int(job_id)))
            self._add_job_event_locked(int(job_id), "heartbeat_failed", {
                "owner": owner, "heartbeat_failures": count,
                "error": str(error or "")[:300],
            })
            warning = False
            if count % HEARTBEAT_WARNING_THRESHOLD == 0:
                warning = True
                self._add_job_event_locked(int(job_id), "heartbeat_warning", {
                    "owner": owner, "heartbeat_failures": count,
                    "threshold": HEARTBEAT_WARNING_THRESHOLD,
                    "job_lost": False,
                })
            return {"ok": True, "lost": False, "heartbeat_failures": count,
                    "warning": warning}

    def recover_expired_jobs(self, now: float | None = None) -> int:
        """Requeue running jobs whose lease expired (for example after a crash)."""
        now_epoch = time.time() if now is None else float(now)
        stamp = utcnow()
        with self._lock, self._conn:
            requeued, _cancelled = self._reclaim_expired_locked(now_epoch, stamp, None)
            return requeued

    def get_job(self, job_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        return self._job_row(row) if row else None

    def update_job(self, job_id: int, status: str, *, result_task_id: str | None = None,
                   error: str | None = None, owner: str | None = None,
                   dead_letter_after: int = DEFAULT_DEAD_LETTER_AFTER) -> bool:
        """Update a job; when ``owner`` is given only the current lease holder may write.

        Failed updates increment ``failures`` and mark the job dead-letter once the
        configured threshold is reached. Manual retry resets the counters.
        """
        if isinstance(dead_letter_after, bool) or not isinstance(dead_letter_after, int) \
                or dead_letter_after < 1:
            raise ValueError("dead_letter_after must be a positive integer")
        fail_inc = 1 if status == "failed" else 0
        sql = ("UPDATE jobs SET status=?, result_task_id=COALESCE(?, result_task_id), "
               "error=?, updated_at=?, failures=failures+?, "
               "dead_letter=CASE WHEN ?=1 AND failures+1>=? THEN 1 ELSE dead_letter END")
        params: list[Any] = [status, result_task_id, (error or "")[:1000] or None, utcnow(),
                             fail_inc, fail_inc, int(dead_letter_after)]
        if status != "running":
            sql += ", lease_owner=NULL, lease_expires_at=NULL, cancel_requested=0"
        sql += " WHERE id=?"
        params.append(job_id)
        if owner is not None:
            sql += " AND status='running' AND lease_owner=?"
            params.append(owner)
        with self._lock, self._conn:
            cur = self._conn.execute(sql, params)
            if cur.rowcount != 1:
                return False
            row = self._conn.execute(
                "SELECT * FROM jobs WHERE id=?", (int(job_id),)).fetchone()
            if row is not None and status in ("done", "failed", "cancelled", "paused"):
                data = {
                    "status": status,
                    "error": row["error"],
                    "result_task_id": row["result_task_id"],
                    "attempts": int(row["attempts"]),
                    "failures": int(row["failures"]),
                    "dead_letter": bool(row["dead_letter"]),
                }
                if owner is not None:
                    data["owner"] = owner
                self._add_job_event_locked(int(job_id), "finished", data)
                if status == "failed" and int(row["dead_letter"]) == 1:
                    self._add_job_event_locked(int(job_id), "dead_letter", data)
            return True

    def retry_job(self, job_id: int) -> dict[str, Any]:
        """Manually requeue a failed/dead-letter, paused or cancelled job."""
        job = self.get_job(job_id)
        if job is None:
            raise ValueError(f"unknown job: {job_id}")
        if job["status"] not in ("failed", "paused", "cancelled"):
            raise ValueError(
                f"job {job_id} has status {job['status']!r}; only failed, paused or cancelled jobs can be retried")
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE jobs SET status='queued', error=NULL, lease_owner=NULL, "
                "lease_expires_at=NULL, cancel_requested=0, failures=0, dead_letter=0, "
                "heartbeat_failures=0, updated_at=? WHERE id=?",
                (utcnow(), int(job_id)))
            self._add_job_event_locked(int(job_id), "retried", {
                "manual": True, "previous_status": job["status"],
            })
        return self.get_job(job_id) or job

    def retry_failed_jobs(self, *, dry_run: bool = False) -> int:
        """Manually requeue all failed jobs (incl. dead-letter); resets counters."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT id FROM jobs WHERE status='failed' ORDER BY id").fetchall()
            if dry_run:
                return len(rows)
            with self._conn:
                cur = self._conn.execute(
                    "UPDATE jobs SET status='queued', error=NULL, lease_owner=NULL, "
                    "lease_expires_at=NULL, cancel_requested=0, failures=0, dead_letter=0, "
                    "heartbeat_failures=0, updated_at=? WHERE status='failed'", (utcnow(),))
                for row in rows:
                    self._add_job_event_locked(int(row["id"]), "retried", {
                        "manual": True, "previous_status": "failed", "bulk": True,
                    })
                return int(cur.rowcount)

    def cancel_queued_jobs(self) -> int:
        """Cancel every queued job; running, paused and finished jobs stay untouched."""
        with self._lock, self._conn:
            cur = self._conn.execute(
                "UPDATE jobs SET status='cancelled', error='cancelled by user', updated_at=? "
                "WHERE status='queued'", (utcnow(),))
            return int(cur.rowcount)

    def cancel_job(self, job_id: int) -> dict[str, Any]:
        """Cancel a job: queued/paused immediately, running cooperatively via a flag."""
        job = self.get_job(job_id)
        if job is None:
            raise ValueError(f"unknown job: {job_id}")
        if job["status"] in ("queued", "paused"):
            self.update_job(job_id, "cancelled", error="cancelled by user")
        elif job["status"] == "running":
            with self._lock, self._conn:
                self._conn.execute(
                    "UPDATE jobs SET cancel_requested=1, updated_at=? WHERE id=? AND status='running'",
                    (utcnow(), int(job_id)))
        else:
            raise ValueError(
                f"job {job_id} has status {job['status']!r}; only queued, paused or running jobs can be cancelled")
        return self.get_job(job_id) or job

    def is_cancel_requested(self, job_id: int) -> bool:
        with self._lock:
            row = self._conn.execute(
                "SELECT cancel_requested FROM jobs WHERE id=?", (int(job_id),)).fetchone()
        return bool(row and row["cancel_requested"])

    def purge_jobs(self, *, status: str = "done", older_than_days: float = 7.0,
                   dry_run: bool = False, now: datetime | None = None) -> int:
        """Delete finished jobs older than the cutoff; never touches tasks or audits."""
        if status not in ("done", "failed", "cancelled", "paused"):
            raise ValueError("purge status must be done, failed, cancelled or paused")
        days = float(older_than_days)
        if days < 0:
            raise ValueError("older_than_days must not be negative")
        reference = now or datetime.now(timezone.utc)
        cutoff = (reference - timedelta(days=days)).isoformat(timespec="seconds")
        with self._lock:
            if dry_run:
                row = self._conn.execute(
                    "SELECT COUNT(*) AS count FROM jobs WHERE status=? AND created_at<=?",
                    (status, cutoff)).fetchone()
                return int(row["count"])
            with self._conn:
                cur = self._conn.execute(
                    "DELETE FROM jobs WHERE status=? AND created_at<=?", (status, cutoff))
                return int(cur.rowcount)

    def job_stats(self, now: float | None = None) -> dict[str, Any]:
        """Aggregate queue counts by status/kind/label/day, attempts and expired leases."""
        now_epoch = time.time() if now is None else float(now)
        with self._lock:
            rows = self._conn.execute(
                "SELECT status, COUNT(*) AS count, COALESCE(SUM(attempts), 0) AS attempts, "
                "COALESCE(MAX(attempts), 0) AS max_attempts FROM jobs GROUP BY status"
            ).fetchall()
            kinds = self._conn.execute(
                "SELECT kind, COUNT(*) AS count FROM jobs GROUP BY kind ORDER BY kind"
            ).fetchall()
            by_day_rows = self._conn.execute(
                "SELECT substr(created_at,1,10) AS day, COUNT(*) AS count FROM jobs "
                "GROUP BY day ORDER BY day"
            ).fetchall()
            by_label_rows = self._conn.execute(
                "SELECT label, COUNT(*) AS count FROM jobs WHERE label IS NOT NULL "
                "GROUP BY label ORDER BY label"
            ).fetchall()
            expired = self._conn.execute(
                "SELECT COUNT(*) AS count FROM jobs WHERE status='running' "
                "AND (lease_expires_at IS NULL OR lease_expires_at < ?)", (now_epoch,)
            ).fetchone()["count"]
        by_status = {"queued": 0, "running": 0, "paused": 0, "done": 0,
                     "failed": 0, "cancelled": 0}
        total_attempts = 0
        max_attempts = 0
        for row in rows:
            by_status[row["status"]] = int(row["count"])
            total_attempts += int(row["attempts"])
            max_attempts = max(max_attempts, int(row["max_attempts"]))
        return {
            "total": sum(by_status.values()),
            "by_status": by_status,
            "by_kind": {row["kind"]: int(row["count"]) for row in kinds},
            "by_day": [{"day": row["day"], "count": int(row["count"])}
                       for row in by_day_rows],
            "by_label": {row["label"]: int(row["count"]) for row in by_label_rows},
            "total_attempts": int(total_attempts),
            "max_attempts": int(max_attempts),
            "expired_leases": int(expired),
        }

    def integrity_check(self) -> str:
        """Run SQLite PRAGMA quick_check and return the result text."""
        with self._lock:
            row = self._conn.execute("PRAGMA quick_check").fetchone()
        return str(row[0]) if row else "unknown"

    def backup(self, destination: str | Path) -> Path:
        """Write a consistent online backup of the SQLite database."""
        dest = Path(destination).expanduser()
        dest.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            target = sqlite3.connect(str(dest))
            try:
                self._conn.backup(target)
                row = target.execute("PRAGMA quick_check").fetchone()
            finally:
                target.close()
        integrity = str(row[0]) if row else "unknown"
        if integrity != "ok":
            raise ValueError(f"backup quick_check failed: {integrity}")
        return dest

    def checkpoint_wal(self) -> dict[str, int]:
        """Flush and truncate the WAL sidecar without changing committed data."""
        with self._lock:
            row = self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        return {
            "busy": int(row[0]) if row else 0,
            "log": int(row[1]) if row else 0,
            "checkpointed": int(row[2]) if row else 0,
        }

    def vacuum(self) -> dict[str, Any]:
        """Compact the SQLite file and report size before/after plus integrity."""
        with self._lock:
            before = self.path.stat().st_size if self.path.exists() else 0
            self._conn.commit()
            self._conn.execute("VACUUM")
            self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            row = self._conn.execute("PRAGMA quick_check").fetchone()
            integrity = str(row[0]) if row else "unknown"
            after = self.path.stat().st_size if self.path.exists() else 0
        return {"size_before": before, "size_after": after, "integrity": integrity}

    @staticmethod
    def _retention_cutoff(days: float, now: datetime | None = None) -> tuple[str, float]:
        if isinstance(days, bool) or not isinstance(days, (int, float)):
            raise ValueError("retention days must be a number")
        value = float(days)
        if not math.isfinite(value) or value <= 0:
            raise ValueError("retention days must be positive")
        reference = now or datetime.now(timezone.utc)
        cutoff_dt = reference - timedelta(days=value)
        return cutoff_dt.isoformat(timespec="seconds"), cutoff_dt.timestamp()

    def prune_retention(self, *, attempts_days: float = 0.0, events_days: float = 0.0,
                        job_events_days: float = 0.0, knowledge_days: float = 0.0,
                        dry_run: bool = False, now: datetime | None = None
                        ) -> dict[str, Any]:
        """Delete old rows by age while protecting running/open jobs and active tasks.

        Days <= 0 disables that table's retention. Attempts/events for pending, running
        or paused tasks (and tasks referenced by open jobs) are never deleted. Job events
        of queued/running/paused jobs are protected. Knowledge with uses > 0 is kept.
        """
        config = {
            "attempts": attempts_days,
            "events": events_days,
            "job_events": job_events_days,
            "knowledge": knowledge_days,
        }
        statements: list[tuple[str, str, tuple[Any, ...]]] = []
        for table, days in config.items():
            if days is None:
                continue
            if isinstance(days, bool) or not isinstance(days, (int, float)):
                raise ValueError("retention days must be a number")
            value = float(days)
            if not math.isfinite(value) or value < 0:
                raise ValueError("retention days must not be negative")
            if value == 0:
                continue
            cutoff, _epoch = self._retention_cutoff(value, now)
            if table == "attempts":
                where = ("created_at < ? AND task_id NOT IN (SELECT id FROM tasks "
                         "WHERE status IN ('pending','running','paused')) "
                         "AND task_id NOT IN (SELECT result_task_id FROM jobs "
                         "WHERE status IN ('queued','running','paused') "
                         "AND result_task_id IS NOT NULL)")
                statements.append((table, where, (cutoff,)))
            elif table == "events":
                where = ("created_at < ? AND task_id NOT IN (SELECT id FROM tasks "
                         "WHERE status IN ('pending','running','paused')) "
                         "AND task_id NOT IN (SELECT result_task_id FROM jobs "
                         "WHERE status IN ('queued','running','paused') "
                         "AND result_task_id IS NOT NULL)")
                statements.append((table, where, (cutoff,)))
            elif table == "job_events":
                where = ("created_at < ? AND job_id NOT IN (SELECT id FROM jobs "
                         "WHERE status IN ('queued','running','paused'))")
                statements.append((table, where, (cutoff,)))
            else:
                where = "updated_at < ? AND uses=0"
                statements.append((table, where, (cutoff,)))
        counts = {"attempts": 0, "events": 0, "job_events": 0, "knowledge": 0}
        with self._lock:
            if dry_run:
                for table, where, params in statements:
                    row = self._conn.execute(
                        f"SELECT COUNT(*) AS count FROM {table} WHERE {where}",
                        params).fetchone()
                    counts[table] = int(row["count"])
            else:
                with self._conn:
                    for table, where, params in statements:
                        cur = self._conn.execute(
                            f"DELETE FROM {table} WHERE {where}", params)
                        counts[table] = int(cur.rowcount)
        return {"dry_run": bool(dry_run), "deleted": counts,
                "total": sum(counts.values())}

    def export_task_archive(self, *, older_than_days: float = 0.0,
                            status: str | None = None, now: datetime | None = None,
                            ) -> list[dict[str, Any]]:
        """Return task records with subtasks, attempts and events for JSONL export."""
        days = float(older_than_days)
        if days < 0:
            raise ValueError("older_than_days must not be negative")
        allowed = ("pending", "running", "paused", "completed", "failed")
        if status is not None and status not in allowed:
            raise ValueError("archive status must be pending, running, paused, completed or failed")
        clauses: list[str] = []
        params: list[Any] = []
        if status is not None:
            clauses.append("status=?")
            params.append(status)
        if days > 0:
            reference = now or datetime.now(timezone.utc)
            cutoff = (reference - timedelta(days=days)).isoformat(timespec="seconds")
            clauses.append("created_at<=?")
            params.append(cutoff)
        sql = "SELECT * FROM tasks"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY created_at, id"
        records: list[dict[str, Any]] = []
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
            for row in rows:
                task = dict(row)
                task_id = task["id"]
                subtasks = [dict(item) for item in self._conn.execute(
                    "SELECT * FROM subtasks WHERE task_id=? ORDER BY ordinal, subtask_id",
                    (task_id,)).fetchall()]
                attempts = [dict(item) for item in self._conn.execute(
                    "SELECT * FROM attempts WHERE task_id=? ORDER BY id", (task_id,)).fetchall()]
                events = [dict(item) for item in self._conn.execute(
                    "SELECT * FROM events WHERE task_id=? ORDER BY id", (task_id,)).fetchall()]
                records.append({
                    "version": 1, "task": task, "subtasks": subtasks,
                    "attempts": attempts, "events": events,
                })
        return records

    def import_task_archive(self, records: list[dict[str, Any]]) -> dict[str, int]:
        """Insert archive records atomically with their original task/row IDs."""
        if not isinstance(records, list):
            raise ValueError("archive must be a list of records")
        counts = {"tasks": 0, "subtasks": 0, "attempts": 0, "events": 0}
        with self._lock, self._conn:
            for index, record in enumerate(records, start=1):
                if not isinstance(record, dict) or record.get("version") != 1:
                    raise ValueError(f"archive record {index}: expected a version 1 object")
                task = record.get("task")
                if not isinstance(task, dict):
                    raise ValueError(f"archive record {index}: missing task object")
                task_id = task.get("id")
                if not isinstance(task_id, str) or not task_id.strip():
                    raise ValueError(f"archive record {index}: task id must be a non-empty string")
                self._insert_archive_row_locked("tasks", task, index)
                counts["tasks"] += 1
                for key, table in (("subtasks", "subtasks"), ("attempts", "attempts"),
                                   ("events", "events")):
                    rows = record.get(key, [])
                    if not isinstance(rows, list):
                        raise ValueError(f"archive record {index}: {key} must be a list")
                    for row in rows:
                        if not isinstance(row, dict):
                            raise ValueError(
                                f"archive record {index}: {key} rows must be objects")
                        if row.get("task_id") != task_id:
                            raise ValueError(
                                f"archive record {index}: {key} row task_id does not match task")
                        self._insert_archive_row_locked(table, row, index)
                        counts[key] += 1
        return counts

    def _insert_archive_row_locked(self, table: str, row: dict[str, Any],
                                   index: int) -> None:
        columns = [item["name"] for item in
                   self._conn.execute(f"PRAGMA table_info({table})").fetchall()]
        missing = [name for name in columns if name not in row]
        if missing:
            raise ValueError(
                f"archive record {index}: {table} row is missing columns: {missing}")
        sql = (f"INSERT OR REPLACE INTO {table} ({','.join(columns)}) "
               f"VALUES ({','.join('?' for _ in columns)})")
        self._conn.execute(sql, [row[name] for name in columns])

    def export_snapshot(self) -> dict[str, Any]:
        """Return tasks, subtasks, attempts, events and jobs as one JSON-safe dict."""
        data: dict[str, Any] = {"version": 1}
        with self._lock:
            for table in EXPORT_TABLES:
                rows = self._conn.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()
                data[table] = [dict(row) for row in rows]
        return data

    def import_snapshot(self, data: dict[str, Any]) -> dict[str, int]:
        """Restore a version-1 snapshot atomically; existing rows with the same key are replaced."""
        if not isinstance(data, dict) or data.get("version") != 1:
            raise ValueError("snapshot must be a JSON object with version 1")
        counts: dict[str, int] = {}
        with self._lock, self._conn:
            for table in EXPORT_TABLES:
                rows = data.get(table, [])
                if not isinstance(rows, list):
                    raise ValueError(f"snapshot table {table} must be a list")
                columns = [row["name"] for row in self._conn.execute(f"PRAGMA table_info({table})")]
                sql = (f"INSERT OR REPLACE INTO {table} ({','.join(columns)}) "
                       f"VALUES ({','.join('?' for _ in columns)})")
                for row in rows:
                    if not isinstance(row, dict):
                        raise ValueError(f"snapshot row in {table} must be an object")
                    missing = [name for name in columns if name not in row]
                    if missing:
                        raise ValueError(
                            f"snapshot row in {table} is missing columns: {missing}")
                    self._conn.execute(sql, [row[name] for name in columns])
                counts[table] = len(rows)
        return counts

    def export_open_jobs(self) -> dict[str, Any]:
        """Export queued/running/paused jobs with IDs, payloads and priorities."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM jobs WHERE status IN ('queued','running','paused') "
                "ORDER BY id").fetchall()
        jobs: list[dict[str, Any]] = []
        for row in rows:
            jobs.append({
                "id": int(row["id"]),
                "kind": row["kind"],
                "payload": json.loads(row["payload_json"]),
                "status": row["status"],
                "label": row["label"],
                "priority": int(row["priority"]),
                "scheduled_at": row["scheduled_at"],
                "created_at": row["created_at"],
            })
        return {"version": 1, "jobs": jobs}

    def import_open_jobs(self, data: dict[str, Any]) -> dict[str, int]:
        """Import open jobs idempotently; running/paused become queued fresh jobs."""
        if not isinstance(data, dict) or data.get("version") != 1:
            raise ValueError("queue export must be a JSON object with version 1")
        jobs = data.get("jobs")
        if not isinstance(jobs, list):
            raise ValueError("queue export table jobs must be a list")
        counts = {"imported": 0, "skipped": 0, "remapped": 0}
        with self._lock, self._conn:
            for index, item in enumerate(jobs, start=1):
                if not isinstance(item, dict):
                    raise ValueError(f"job {index}: expected an object")
                kind = item.get("kind")
                if kind not in ("run", "resume"):
                    raise ValueError(f"job {index}: kind must be 'run' or 'resume'")
                payload = item.get("payload")
                if not isinstance(payload, dict):
                    raise ValueError(f"job {index}: payload must be an object")
                payload_json = json.dumps(payload, sort_keys=True)
                try:
                    priority = self._clean_priority(item.get("priority", 0))
                except ValueError as exc:
                    raise ValueError(f"job {index}: {exc}") from exc
                label = item.get("label")
                if label is not None and not isinstance(label, str):
                    raise ValueError(f"job {index}: label must be a string")
                clean_label = (label.strip()[:100] or None) if label is not None else None
                try:
                    scheduled_at = self._clean_schedule(item.get("scheduled_at"))
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"job {index}: scheduled_at is invalid: {exc}") from exc
                created_at = item.get("created_at")
                clean_created = (str(created_at).strip()[:64]
                                 if isinstance(created_at, str) and created_at.strip()
                                 else utcnow())
                source_id = item.get("id")
                if source_id is not None and (
                        isinstance(source_id, bool) or not isinstance(source_id, int)
                        or source_id <= 0):
                    raise ValueError(f"job {index}: id must be a positive integer")
                if source_id is not None:
                    same_source = self._conn.execute(
                        "SELECT id FROM jobs WHERE id=? AND kind=? AND payload_json=?",
                        (int(source_id), kind, payload_json)).fetchone()
                    if same_source is not None:
                        counts["skipped"] += 1
                        continue
                duplicate = self._conn.execute(
                    "SELECT id FROM jobs WHERE kind=? AND payload_json=? "
                    "AND status IN ('queued','running','paused') ORDER BY id LIMIT 1",
                    (kind, payload_json)).fetchone()
                if duplicate is not None:
                    counts["skipped"] += 1
                    continue
                target_id: int | None = None
                if source_id is not None:
                    existing = self._conn.execute(
                        "SELECT id FROM jobs WHERE id=?", (int(source_id),)).fetchone()
                    if existing is None:
                        target_id = int(source_id)
                    else:
                        row = self._conn.execute(
                            "SELECT COALESCE(MAX(id), 0) + 1 AS next_id FROM jobs").fetchone()
                        target_id = int(row["next_id"])
                        counts["remapped"] += 1
                if target_id is None:
                    row = self._conn.execute(
                        "SELECT COALESCE(MAX(id), 0) + 1 AS next_id FROM jobs").fetchone()
                    target_id = int(row["next_id"])
                now = utcnow()
                self._conn.execute(
                    "INSERT INTO jobs(id,kind,payload_json,status,label,created_at,updated_at,"
                    "scheduled_at,priority) VALUES(?,?,?,'queued',?,?,?,?,?)",
                    (target_id, kind, payload_json, clean_label, clean_created, now,
                     scheduled_at, priority))
                self._add_job_event_locked(target_id, "enqueued", {
                    "kind": kind, "priority": priority, "scheduled_at": scheduled_at,
                    "label": clean_label, "imported": True,
                })
                counts["imported"] += 1
        return counts

    def list_jobs(self, limit: int = 50, *, status: str | None = None,
                  kind: str | None = None, sort: str = "id", has_error: bool = False,
                  label: str | None = None) -> list[dict[str, Any]]:
        order = {
            "id": "id DESC",
            "updated": "updated_at DESC, id DESC",
            "attempts": "attempts DESC, id DESC",
            "priority": "priority DESC, id DESC",
        }.get(sort)
        if order is None:
            raise ValueError("sort must be id, updated or attempts")
        sql = "SELECT * FROM jobs"
        clauses: list[str] = []
        params: list[Any] = []
        if status:
            clauses.append("status=?")
            params.append(status)
        if kind:
            clauses.append("kind=?")
            params.append(kind)
        if has_error:
            clauses.append("error IS NOT NULL AND TRIM(error) != ''")
        if label is not None:
            clauses.append("label=?")
            params.append(label)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += f" ORDER BY {order} LIMIT ?"
        params.append(int(limit))
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        return [self._job_row(row) for row in rows]

    def has_queued_resume(self, task_id: str) -> bool:
        with self._lock:
            rows = self._conn.execute(
                "SELECT payload_json FROM jobs WHERE kind='resume' AND status='queued'").fetchall()
        return any(json.loads(row["payload_json"]).get("task_id") == task_id for row in rows)

    def list_experiments(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM experiments ORDER BY id").fetchall()
        out = []
        for row in rows:
            item = dict(row)
            for key in ("candidate", "baseline_policy"):
                src = item.pop("candidate_json" if key == "candidate" else "baseline_json")
                item[key] = json.loads(src)
            item["baseline_metrics"] = json.loads(item.pop("baseline_metrics_json"))
            item["candidate_metrics"] = json.loads(item.pop("candidate_metrics_json"))
            item["adopted"] = bool(item["adopted"])
            out.append(item)
        return out
