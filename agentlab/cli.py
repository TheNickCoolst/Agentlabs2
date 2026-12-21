"""Command line interface for AgentLab."""
from __future__ import annotations

import argparse
import io
import json
import os
import random
import re
import secrets
import shutil
import signal
import socket
import sqlite3
import sys
import threading
import time
import unicodedata
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

from . import __version__
from .app import AgentLab, default_home
from .archive import export_task_archive, import_task_archive, move_task_archive
from .config import backend_env, load_config
from .benchmarks import (
    compare_summaries, run_full_benchmark, run_multi_seed_benchmark, run_scalability,
)
from .evolve import run_evolution
from .online_eval import run_online_benchmark
from .paths import read_json_file, validate_io_path
from .planner import plan_structured, plan_topology, render_plan_dag
from .redact import redact_env_value, redact_text
from .reporting import (
    build_task_comparison, render_task_comparison, render_task_markdown,
)
from .router import check_models
from .scheduling import format_schedule_time, parse_schedule_time
from .store import MAX_KNOWLEDGE_CONTENT_CHARS, Store
from .templates import parse_variables as parse_template_variables
from .templates import render_template
from .types import KINDS, AgentLabError, Budget, BudgetPaused, Plan, Policy, Subtask
from .verification import registered_verifiers, verify_subtask
from .watch import watch_goal_file
from .webhook import post_job_event


EXIT_SUCCESS = 0
EXIT_ERROR = 1
EXIT_PAUSED = 2
EXIT_BUDGET = 3
EXIT_LEASE_LOST = 4


def _next_step_hint(message: str) -> str:
    """Return a concrete next command for a user-facing CLI error."""
    lower = str(message).lower()
    if "budget" in lower or "cost limit" in lower:
        return ("agentlab resume <task_id> --max-tokens 40000 "
                "(or raise the matching --max-* limit)")
    if "lease" in lower:
        return "agentlab doctor, then agentlab queue work --until-done"
    if "paused" in lower:
        return "agentlab resume <task_id>"
    if "unknown task" in lower:
        return "agentlab status (lists task ids)"
    if "unknown job" in lower:
        return "agentlab queue list (lists job ids)"
    if "unknown profile" in lower:
        return "agentlab profile list"
    if "unknown template" in lower:
        return "agentlab template list"
    if "config file" in lower or "config" in lower and "toml" in lower:
        return "agentlab config show --json"
    if "profile name" in lower:
        return "agentlab profile set <name> --max-tokens 9000"
    if "aborted" in lower:
        return "repeat the command with --yes to confirm"
    return "agentlab --help or agentlab doctor for diagnostics"


def _error(message: str) -> None:
    """Print a CLI error plus the next useful command to stderr."""
    print(message, file=sys.stderr)
    print(f"Next: {_next_step_hint(message)}", file=sys.stderr)


def _is_budget_text(text: str | None) -> bool:
    lower = str(text or "").lower()
    return any(part in lower for part in ("budget", "cost limit", "daily cost"))


def _task_exit_code(task: dict[str, Any]) -> int:
    status = task.get("status")
    if status == "completed":
        return EXIT_SUCCESS
    if status == "paused":
        return EXIT_BUDGET if _is_budget_text(task.get("error")) else EXIT_PAUSED
    return EXIT_ERROR


def _is_json_output(args: argparse.Namespace) -> bool:
    return bool(getattr(args, "json", False)) or getattr(args, "format", None) == "jsonl"


ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
ASCII_REPLACEMENTS = {
    "ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue",
    "ß": "ss", "–": "-", "—": "-", "→": "->", "←": "<-", "…": "...",
    "✓": "ok", "✗": "x", "•": "-", "×": "x", "µ": "u", "€": "EUR",
    "„": '"', "“": '"', "”": '"', "’": "'", "‘": "'",
}


def _terminal_width() -> int:
    raw = os.environ.get("COLUMNS", "").strip()
    try:
        width = int(raw) if raw else shutil.get_terminal_size((80, 24)).columns
    except (ValueError, OSError):
        width = 80
    return max(20, min(200, width))


def _to_ascii(text: str) -> str:
    out = "".join(ASCII_REPLACEMENTS.get(ch, ch) for ch in text)
    normalized = unicodedata.normalize("NFKD", out)
    return normalized.encode("ascii", "replace").decode("ascii")


def _strip_control_chars(text: str, *, ascii_fallback: bool = False,
                         keep_newlines: bool = False) -> str:
    """Remove ANSI escapes and control characters from a user-facing string."""
    cleaned = ANSI_ESCAPE_RE.sub("", str(text))
    out: list[str] = []
    for ch in cleaned:
        code = ord(ch)
        if code == 10 and keep_newlines:
            out.append("\n")
        elif code in (9, 10, 13):
            out.append(" ")
        elif code < 32 or 127 <= code <= 159:
            continue
        else:
            out.append(ch)
    result = "".join(out)
    return _to_ascii(result) if ascii_fallback else result


def _sanitize_json_value(value: Any) -> Any:
    if isinstance(value, str):
        return _strip_control_chars(value)
    if isinstance(value, dict):
        return {str(key): _sanitize_json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_json_value(item) for item in value]
    return value


def _format_text_output(text: str) -> str:
    """Apply ASCII fallback for NO_COLOR/narrow terminals and clip long lines."""
    width = _terminal_width()
    no_color = os.environ.get("NO_COLOR", "") not in ("", "0")
    ascii_fallback = no_color or os.environ.get("AGENTLAB_ASCII") == "1" or width < 60
    cleaned = _strip_control_chars(text, ascii_fallback=ascii_fallback,
                                   keep_newlines=True)
    if width >= 80:
        return cleaned
    lines: list[str] = []
    for line in cleaned.splitlines(keepends=True):
        newline = "\n" if line.endswith("\n") else ""
        body = line[:-1] if newline else line
        if len(body) > width:
            body = body[:max(0, width - 3)] + "..."
        lines.append(body + newline)
    return "".join(lines)


def _print_json(data: Any) -> None:
    print(json.dumps(_sanitize_json_value(data), indent=2, ensure_ascii=False))


def _confirm(args: argparse.Namespace, question: str) -> None:
    """Ask before destructive actions unless the global --yes flag is set."""
    if getattr(args, "yes", False):
        return
    try:
        answer = input(f"{question} [y/N] ").strip().lower()
    except EOFError:
        answer = ""
    if answer not in ("y", "yes"):
        raise ValueError("aborted; pass --yes to confirm non-interactive")


_BUDGET_KEYS = ("max_tokens", "max_cost_usd", "max_daily_cost_usd", "max_seconds",
                "max_agents", "max_parallel", "max_attempts", "max_steps", "max_replans")


def _budget_kwargs(args: argparse.Namespace, *, resume: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in _BUDGET_KEYS:
        value = getattr(args, key, None)
        if value is not None:
            out[key] = value
    if not resume:
        defaults = Budget()
        for key in _BUDGET_KEYS:
            out.setdefault(key, getattr(defaults, key))
    return out


def _budget_from_args(args: argparse.Namespace, *, resume: bool = False,
                      profile_budget: dict[str, Any] | None = None) -> Budget:
    if profile_budget is None:
        return Budget(**_budget_kwargs(args, resume=resume))
    base = Budget.from_dict(profile_budget).to_dict()
    for key in _BUDGET_KEYS:
        value = getattr(args, key, None)
        if value is not None:
            base[key] = value
    return Budget(**base)


def _selected_profile(args: argparse.Namespace, store: Store) -> dict[str, Any] | None:
    """Resolve --profile or AGENTLAB_PROFILE from the selected home's store."""
    name = getattr(args, "profile", None) or os.environ.get("AGENTLAB_PROFILE", "").strip()
    if not name:
        return None
    row = store.get_profile(name)
    if row is None:
        raise ValueError(f"unknown profile: {name}")
    return row


def _load_cli_config(args: argparse.Namespace) -> dict[str, Any]:
    return load_config(getattr(args, "config", None))


def _effective_env(config: dict[str, Any]) -> dict[str, str]:
    """Merge [backend] config values under explicit AGENTLAB_* environment values."""
    env = dict(os.environ)
    for key, value in backend_env(config).items():
        env.setdefault(key, value)
    return env


def _effective_budget(args: argparse.Namespace, config: dict[str, Any],
                      profile: dict[str, Any] | None = None) -> Budget:
    """Budget precedence: defaults < config file < profile < explicit CLI flags."""
    base = Budget().to_dict()
    for key in _BUDGET_KEYS:
        if key in config.get("budget", {}):
            base[key] = config["budget"][key]
    if profile is not None:
        base.update(Budget.from_dict(profile["budget"]).to_dict())
    for key in _BUDGET_KEYS:
        value = getattr(args, key, None)
        if value is not None:
            base[key] = value
    return Budget(**base)


def _effective_policy(app: AgentLab, config: dict[str, Any],
                      profile: dict[str, Any] | None = None) -> Policy:
    """Policy precedence: stored active policy < config file < profile."""
    base = app.active_policy.to_dict()
    if config.get("policy"):
        base = Policy.from_dict(config["policy"]).to_dict()
    if profile is not None:
        base = Policy.from_dict(profile["policy"]).to_dict()
    return Policy.from_dict(base)


def _add_budget_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--max-tokens", type=int, default=None, help="cumulative token budget")
    parser.add_argument("--max-cost-usd", type=float, default=None, help="cumulative cost limit")
    parser.add_argument("--max-daily-cost-usd", type=float, default=None,
                        help="UTC-day cost limit across all tasks in this home")
    parser.add_argument("--max-seconds", type=float, default=None, help="time slice per invocation")
    parser.add_argument("--max-agents", type=int, default=None, help="cumulative agent limit")
    parser.add_argument("--max-parallel", type=int, default=None, help="parallel worker width 1..16")
    parser.add_argument("--max-attempts", type=int, default=None, help="attempts per subtask 1..8")
    parser.add_argument("--max-steps", type=int, default=None, help="subtasks per invocation (0=unlimited)")
    parser.add_argument("--max-replans", type=int, default=None,
                        help="deterministic plan repairs per task 0..8 (default 2)")


def _print_task(task: dict[str, Any], as_json: bool = False, *,
                quiet: bool = False, verbose: bool = False) -> int:
    if as_json:
        _print_json(task)
    else:
        usage = task.get("usage", {})
        print(f"Task:   {task.get('id')}")
        print(f"Status: {task.get('status')}")
        if task.get("answer") is not None:
            print(f"Answer: {task.get('answer')}")
        if task.get("error"):
            print(f"Detail: {task.get('error')}")
        if not quiet:
            print(
                "Usage:  tokens={}/{} (prompt/completion), model_calls={}, tool_calls={}, "
                "agents={}, cost_usd={}, backend_ms={}".format(
                    usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0),
                    usage.get("model_calls", 0), usage.get("tool_calls", 0),
                    usage.get("agents", 0), usage.get("cost_usd", 0.0),
                    round(float(usage.get("latency_ms", 0.0)), 2),
                )
            )
        if task.get("status") == "paused":
            print(f"Resume: agentlab resume {task.get('id')}")
            if _is_budget_text(task.get("error")):
                print(f"Next: agentlab resume {task.get('id')} --max-tokens 40000 "
                      "(or raise the matching --max-* limit)")
            else:
                print(f"Next: agentlab resume {task.get('id')}")
        if verbose and not quiet:
            tags = task.get("tags") or []
            print(f"Tags: {','.join(tags) if tags else '-'}")
            print(f"Plan hash: {task.get('config', {}).get('plan_hash', '-')}")
            print(f"Updated: {task.get('updated_at', '-')}")
    return _task_exit_code(task)


def cmd_run(args: argparse.Namespace) -> int:
    goal = " ".join(args.goal).strip()
    config = _load_cli_config(args)
    app = AgentLab(args.home, seed=args.seed, planner=args.planner,
                   offline_only=args.offline_only,
                   env=_effective_env(config),
                   dynamic_parallel=getattr(args, "dynamic_parallel", False))
    try:
        profile = _selected_profile(args, app.store)
        budget = _effective_budget(args, config, profile)
        policy = _effective_policy(app, config, profile)
        template_name = getattr(args, "template", None)
        from_file = getattr(args, "from_file", None)
        if from_file is not None:
            if goal or template_name:
                raise ValueError("run accepts goal text, --template or --from-file, not a combination")
            try:
                if from_file == "-":
                    raw_goal = sys.stdin.read()
                else:
                    raw_goal = Path(from_file).expanduser().read_text(encoding="utf-8")
            except OSError as exc:
                raise ValueError(f"cannot read goal file: {exc}") from exc
            goal = raw_goal.strip()
            if not goal:
                raise ValueError("goal file is empty")
        elif template_name:
            if goal:
                raise ValueError("run accepts goal text or --template, not both")
            template = app.store.get_template(template_name)
            if template is None:
                raise ValueError(f"unknown template: {template_name}")
            variables = parse_template_variables(getattr(args, "var", None))
            goal = render_template(template["template"], variables).strip()
            if not goal:
                raise ValueError("template rendered an empty goal")
        elif not goal:
            raise ValueError("run needs goal text, --template or --from-file")
        if getattr(args, "dry_run", False):
            preview = app.dry_run(goal, budget=budget)
            if args.json:
                _print_json(preview)
            else:
                print("Dry run: no model call was made.")
                print(f"Planner: {preview['planner']} (requested {preview['planner_requested']})")
                print(f"Plan hash: {preview['plan_hash']}")
                plan = Plan.from_dict(preview["plan"])
                rows = [{"subtask_id": sub.id, "status": "planned"} for sub in plan.subtasks]
                print(render_plan_dag(plan, rows))
                print(f"Workers: {preview['workers']} of {preview['subtasks']} subtasks")
                print(f"Model calls: {preview['model_calls']} (first round ~"
                      f"{preview['estimated_first_round_calls']}, max {preview['max_model_calls']})")
                print(f"Prompt tokens estimate: {preview['estimated_prompt_tokens']}")
                print(f"Worst-case tokens: {preview['worst_case_tokens']} / "
                      f"budget {preview['budget_max_tokens']} "
                      f"(fits={preview['fits_token_budget']})")
                print(f"Cost estimate: first round ${preview['estimated_first_round_cost_usd']:.6f}, "
                      f"worst case ${preview['worst_case_cost_usd']:.6f} "
                      f"(model={preview['cost_model']}, "
                      f"budget {preview['budget_max_cost_usd']}, "
                      f"fits={preview['fits_cost_budget']})")
            return 0
        task = app.run(
            goal, budget=budget, policy=policy,
            tags=getattr(args, "tag", None))
    finally:
        app.close()
    return _print_task(task, args.json, quiet=getattr(args, "quiet", False),
                       verbose=getattr(args, "verbose_global", False))


def cmd_resume(args: argparse.Namespace) -> int:
    app = AgentLab(args.home, seed=args.seed, planner=args.planner,
                   offline_only=args.offline_only)
    try:
        overrides = _budget_kwargs(args, resume=True)
        task = app.resume(args.task_id, **overrides)
    finally:
        app.close()
    return _print_task(task, args.json, quiet=getattr(args, "quiet", False),
                       verbose=getattr(args, "verbose_global", False))


def cmd_status(args: argparse.Namespace) -> int:
    app = AgentLab(args.home, offline_only=True)
    try:
        if getattr(args, "follow", False) and not args.task_id:
            raise ValueError("status --follow needs a task_id")
        if getattr(args, "follow", False) and args.task_id:
            interval = float(getattr(args, "poll_interval", 0.5))
            if interval < 0:
                raise ValueError("poll_interval must not be negative")
            last_status = None
            while True:
                current = app.store.get_task(args.task_id)
                if current is None:
                    _error(f"Unknown task: {args.task_id}")
                    return EXIT_ERROR
                status = current["status"]
                if not args.json and status != last_status:
                    print(f"{current['id']} status={status}", flush=True)
                last_status = status
                if status not in ("pending", "running"):
                    break
                try:
                    time.sleep(interval)
                except KeyboardInterrupt:
                    print(f"Interrupted while following {args.task_id}. "
                          f"Next: agentlab status {args.task_id}", file=sys.stderr)
                    return 130
        if args.task_id:
            task = app.store.get_task(args.task_id)
            if task is None:
                _error(f"Unknown task: {args.task_id}")
                return EXIT_ERROR
            subtasks = app.store.list_subtasks(args.task_id)
            attempts = app.store.list_attempts(args.task_id)
            if args.json:
                _print_json({"task": task, "subtasks": subtasks, "attempts": attempts})
            else:
                _print_task(task, quiet=getattr(args, "quiet", False),
                            verbose=getattr(args, "verbose_global", False))
                print("Subtasks:")
                for row in subtasks:
                    result = row.get("result") or {}
                    print(f"  - {row['subtask_id']} [{row['spec']['kind']}] status={row['status']} "
                          f"attempts={result.get('attempts', 0)} "
                          f"verified={result.get('verified')} error={row.get('error') or '-'}")
                print(f"Attempts recorded: {len(attempts)}")
        else:
            tasks = app.store.list_tasks(limit=args.limit, status=args.status,
                                         search=args.search, tag=args.tag)
            if args.json:
                _print_json(tasks)
            else:
                if not tasks:
                    print("No tasks found." if (args.status or args.search or args.tag)
                          else "No tasks yet.")
                for task in tasks:
                    goal = " ".join(task["goal"].split())[:70]
                    tag_note = f"  tags={','.join(task['tags'])}" if task.get("tags") else ""
                    print(f"{task['id']}  {task['status']:<9}  {task['created_at']}  {goal}{tag_note}")
    finally:
        app.close()
    return 0


def cmd_plan(args: argparse.Namespace) -> int:
    app = AgentLab(args.home, offline_only=True)
    try:
        task = app.store.get_task(args.task_id)
        if task is None:
            _error(f"Unknown task: {args.task_id}")
            return EXIT_ERROR
        plan = Plan.from_dict(task["plan"])
        subtasks = app.store.list_subtasks(args.task_id)
        dag = render_plan_dag(plan, subtasks)
        if args.json:
            _print_json({
                "task_id": args.task_id, "status": task["status"],
                "planner": plan.planner, "root_id": plan.root_id,
                "plan_hash": task["config"].get("plan_hash"),
                "topology": plan_topology(plan),
                "subtasks": [
                    {"id": row["subtask_id"], "kind": row["spec"]["kind"],
                     "status": row["status"], "depends_on": row["spec"].get("depends_on", []),
                     "part_label": row["spec"].get("part_label")}
                    for row in subtasks
                ],
                "dag": dag,
            })
        else:
            print(f"Plan for {args.task_id} ({task['status']}): planner={plan.planner} "
                  f"root={plan.root_id}")
            print(dag)
    finally:
        app.close()
    return 0


def cmd_trace(args: argparse.Namespace) -> int:
    if args.json and getattr(args, "format", "text") == "jsonl":
        raise ValueError("--json cannot be combined with --format jsonl")
    app = AgentLab(args.home, offline_only=True)
    try:
        if app.store.get_task(args.task_id) is None:
            _error(f"Unknown task: {args.task_id}")
            return EXIT_ERROR
        events = app.store.list_events(args.task_id, limit=args.limit)
        if args.event_type or args.subtask:
            events = app.store.list_events(args.task_id, limit=100000)
            if args.event_type:
                events = [e for e in events if e["type"] == args.event_type]
            if args.subtask:
                events = [e for e in events
                          if str((e.get("data") or {}).get("subtask_id", "")) == args.subtask]
            events = events[-args.limit:] if args.limit > 0 else []
        attempts = app.store.list_attempts(args.task_id)
        if args.subtask:
            attempts = [row for row in attempts if row["subtask_id"] == args.subtask]
        if args.json:
            _print_json({"events": events, "attempts": attempts})
        elif getattr(args, "format", "text") == "jsonl":
            for event in events:
                print(json.dumps(_sanitize_json_value(event), ensure_ascii=False))
        else:
            for event in events:
                data = event["data"]
                detail = data.get("subtask_id") or data.get("planner") or ""
                if event["type"] in ("retry_scheduled", "retry_skipped"):
                    extra = (f"expected={data.get('expected', '')} "
                             f"received={data.get('received', '')} "
                             f"reason={data.get('reason', '')}")
                else:
                    extra = (data.get("detail") or data.get("reason")
                             or data.get("error") or "")
                print(f"{event['created_at']}  {event['type']:<18} {detail:<14} {str(extra)[:110]}")
            print(f"\nModel attempts: {len(attempts)}")
            for row in attempts:
                print(f"  {row['subtask_id']:<10} {row['role']:<22} model={row['model']} "
                      f"variant={row['prompt_variant']} verified={bool(row['verified'])} "
                      f"tokens={row['prompt_tokens']}+{row['completion_tokens']} "
                      f"seed={row.get('seed', 0)} origin={row.get('seed_origin', '-')} "
                      f"error={(row['error'] or '')[:70]}")
    finally:
        app.close()
    return 0


def cmd_knowledge(args: argparse.Namespace) -> int:
    app = AgentLab(args.home, offline_only=True)
    try:
        if args.knowledge_command == "add":
            app.memory.add_knowledge(args.kind, args.key, args.content,
                                     source=args.source, confidence=args.confidence,
                                     tags=args.tag)
            print(f"Stored knowledge {args.kind}:{args.key}")
        elif args.knowledge_command == "list":
            rows = app.memory.list(kind=args.kind, limit=args.limit,
                                    min_confidence=args.min_confidence, tag=args.tag)
            if args.json:
                _print_json(rows)
            else:
                for row in rows:
                    tag_note = f" tags={','.join(row['tags'])}" if row.get("tags") else ""
                    print(f"[{row['kind']}:{row['key']}] conf={row['confidence']} "
                          f"uses={row['uses']}{tag_note} {row['content'][:140]}")
        elif args.knowledge_command == "search":
            rows = app.memory.search(args.query, limit=args.limit)
            if args.json:
                _print_json(rows)
            else:
                for row in rows:
                    print(f"[{row['kind']}:{row['key']}] {row['content'][:180]}")
        elif args.knowledge_command == "export":
            rows = app.memory.list(limit=100000)
            items = [
                {"kind": row["kind"], "key": row["key"], "content": row["content"],
                 "source": row["source"], "confidence": row["confidence"],
                 "tags": row.get("tags", [])}
                for row in rows
            ]
            dest = validate_io_path(args.path)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(json.dumps({"version": 1, "items": items}, indent=2,
                                       ensure_ascii=False), encoding="utf-8")
            print(f"Exported {len(items)} knowledge items to {dest}")
        elif args.knowledge_command == "import":
            src = validate_io_path(args.path)
            raw = read_json_file(src, label="knowledge import")
            items = raw.get("items") if isinstance(raw, dict) else raw
            if not isinstance(items, list):
                raise ValueError("knowledge import must be a JSON list or an object with an 'items' list")
            pending: list[tuple[str, str, str, str, float, Any]] = []
            skipped = 0
            for item in items:
                if not isinstance(item, dict):
                    raise ValueError("each knowledge item must be an object")
                kind = str(item.get("kind", "")).strip()
                key = str(item.get("key", "")).strip()
                content = str(item.get("content", "")).strip()
                source = str(item.get("source", "import")).strip() or "import"
                try:
                    confidence = float(item.get("confidence", 0.5))
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"invalid confidence for {kind}:{key}") from exc
                if not (0.0 <= confidence <= 1.0):
                    raise ValueError(f"confidence out of range for {kind}:{key}")
                raw_tags = item.get("tags", [])
                if isinstance(raw_tags, str):
                    raw_tags = raw_tags.split(",")
                if not isinstance(raw_tags, list):
                    raise ValueError(f"invalid tags for {kind}:{key}")
                if not kind or not key or not content:
                    skipped += 1
                    continue
                if len(content) > MAX_KNOWLEDGE_CONTENT_CHARS:
                    raise ValueError(
                        f"knowledge content for {kind}:{key} exceeds "
                        f"{MAX_KNOWLEDGE_CONTENT_CHARS} characters")
                pending.append((kind, key, content, source, confidence, raw_tags))
            for kind, key, content, source, confidence, raw_tags in pending:
                app.memory.add_knowledge(kind, key, content, source=source,
                                         confidence=confidence, tags=raw_tags)
            imported = len(pending)
            print(f"Imported {imported} knowledge items from {src}" + (f" ({skipped} skipped)" if skipped else ""))
        elif args.knowledge_command == "delete":
            if not app.memory.delete_knowledge(args.kind, args.key, args.reason):
                raise ValueError(f"knowledge not found: {args.kind}:{args.key}")
            print(f"Deleted knowledge {args.kind}:{args.key} (reason: {args.reason})")
        elif args.knowledge_command == "conflicts":
            rows = app.memory.knowledge_conflicts(kind=args.kind, limit=args.limit)
            if args.json:
                _print_json(rows)
            elif not rows:
                print("No knowledge conflicts")
            else:
                for row in rows:
                    print(f"[{row['kind']}:{row['key']}] old={row['old_content'][:80]!r} "
                          f"new={row['new_content'][:80]!r} at={row['created_at']}")
        elif args.knowledge_command == "audit":
            rows = app.memory.knowledge_audit(limit=args.limit)
            if args.json:
                _print_json(rows)
            elif not rows:
                print("No knowledge deletions recorded")
            else:
                for row in rows:
                    print(f"[{row['kind']}:{row['key']}] reason={row['reason']} "
                          f"at={row['created_at']}")
    finally:
        app.close()
    return 0


def format_ascii_table(headers: list[str], rows: list[list[str]]) -> str:
    """Render a simple deterministic ASCII table without extra dependencies."""
    widths = [len(str(header)) for header in headers]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(str(cell)))

    def render(values: list[str]) -> str:
        return "| " + " | ".join(
            str(value).ljust(widths[index]) for index, value in enumerate(values)) + " |"

    border = "+-" + "-+-".join("-" * width for width in widths) + "-+"
    lines = [border, render(headers), border]
    lines.extend(render(row) for row in rows)
    lines.append(border)
    return "\n".join(lines)


def cmd_usage(args: argparse.Namespace) -> int:
    store = Store((Path(args.home).expanduser() if args.home else default_home()) / "agentlab.db")
    try:
        summary = store.usage_summary(days=args.days)
        if args.json:
            _print_json(summary)
        elif args.cost_per_day:
            scope = f"last {args.days} day(s)" if args.days is not None else "all time"
            rows = [[row["day"], str(row["attempts"]), str(row["total_tokens"]),
                     f"{row['cost_usd']:.6f}"] for row in summary["by_day"]]
            print(f"Cost per day ({scope}):")
            print(format_ascii_table(["day", "attempts", "tokens", "cost_usd"], rows))
        else:
            scope = f"last {args.days} day(s)" if args.days is not None else "all time"
            print(f"Usage ({scope}): attempts={summary['attempts']} "
                  f"verified={summary['verified_attempts']} "
                  f"tokens={summary['total_tokens']} "
                  f"(prompt={summary['prompt_tokens']}, completion={summary['completion_tokens']}) "
                  f"cost_usd={summary['cost_usd']:.6f} latency_ms={summary['latency_ms']:.1f}")
            for row in summary["by_day"]:
                print(f"  {row['day']}  attempts={row['attempts']:<4} "
                      f"tokens={row['total_tokens']:<7} cost_usd={row['cost_usd']:.6f}")
            for row in summary["by_model"]:
                print(f"  model={row['model'] or '-'}  attempts={row['attempts']:<4} "
                      f"tokens={row['total_tokens']:<7} cost_usd={row['cost_usd']:.6f}")
    finally:
        store.close()
    return 0


def cmd_memory(args: argparse.Namespace) -> int:
    app = AgentLab(args.home, offline_only=True)
    try:
        if args.memory_command == "errors":
            rows = app.store.list_error_patterns(kind=args.kind)
            _print_json(rows) if args.json else [print(
                f"{r['signature']}  {r['kind']}  seen={r['occurrences']}  fix={r['fix_hint'] or '-'}  "
                f"{r['example'][:90]}") for r in rows]
        elif args.memory_command == "reflections":
            rows = app.store.list_reflections(kind=args.kind, limit=args.limit)
            _print_json(rows) if args.json else [print(
                f"{r['id']} {r['subtask_kind']} [{r['error_signature']}] {r['lesson'][:110]} "
                f"resolution={r['resolution'] or '-'}") for r in rows]
        elif args.memory_command == "lessons":
            lessons = app.memory.lessons(args.kind, limit=args.limit, sort=args.sort,
                                         query=args.query)
            _print_json(lessons) if args.json else [print(f"- {item}") for item in lessons]
        elif args.memory_command == "export":
            snapshot = app.memory.export_memory()
            dest = validate_io_path(args.path)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False), encoding="utf-8")
            print(f"Exported {len(snapshot['error_patterns'])} error patterns and "
                  f"{len(snapshot['reflections'])} lessons to {dest}")
        elif args.memory_command == "import":
            src = validate_io_path(args.path)
            raw = read_json_file(src, label="memory import")
            counts = app.memory.import_memory(raw)
            skipped = counts["skipped_error_patterns"] + counts["skipped_reflections"]
            print(f"Imported {counts['error_patterns']} error patterns and "
                  f"{counts['reflections']} lessons from {src}"
                  + (f" ({skipped} duplicates skipped)" if skipped else ""))
        elif args.memory_command == "prompts":
            rows = app.store.get_prompt_stats(args.role)
            _print_json(rows) if args.json else [print(
                f"{r['role']:<24} {r['variant']:<9} trials={r['trials']:<4} "
                f"successes={r['successes']:<4} reward_sum={r['reward_sum']:.2f} "
                f"ucb={r.get('ucb', 0.0):.4f} rank={r.get('rank', '-')}") for r in rows]
        elif args.memory_command == "conflicts":
            rows = app.memory.knowledge_conflicts(kind=args.kind, limit=args.limit)
            _print_json(rows) if args.json else [print(
                f"[{r['kind']}:{r['key']}] old={str(r.get('old_content', ''))[:80]!r} "
                f"new={str(r.get('new_content', ''))[:80]!r} at={r.get('created_at')}")
                for r in rows] if rows else print("No knowledge conflicts")
        elif args.memory_command == "forget":
            if not app.memory.forget(args.kind, args.key, args.reason):
                raise ValueError(f"knowledge not found: {args.kind}:{args.key}")
            print(f"Forgot knowledge {args.kind}:{args.key} (reason: {args.reason})")
        elif args.memory_command == "models":
            rows = app.store.get_model_stats(args.role)
            _print_json(rows) if args.json else [print(
                f"{r['model']:<18} {r['role']:<24} trials={r['trials']:<4} "
                f"successes={r['successes']:<4} rate={r['success_rate']:.3f} "
                f"ci95=[{r['ci95_low']:.3f}, {r['ci95_high']:.3f}] "
                f"cost={r['total_cost']:.6f}") for r in rows]
        elif args.memory_command == "repairs":
            if getattr(args, "by_signature", False):
                sig_rows = app.memory.repair_signature_stats()
                if args.json:
                    _print_json(sig_rows)
                elif not sig_rows:
                    print("No plan repairs recorded")
                else:
                    for row in sig_rows:
                        print(f"{row['signature']:<36} {row['strategy']:<18} "
                              f"repairs={row['repairs']:<4} successes={row['successes']:<4} "
                              f"rate={row['success_rate']:.3f}")
            else:
                rows = app.memory.repair_strategy_stats()
                if args.json:
                    _print_json(rows)
                elif not rows:
                    print("No plan repairs recorded")
                else:
                    for row in rows:
                        print(f"{row['strategy']:<18} repairs={row['repairs']:<4} "
                              f"successes={row['successes']:<4} rate={row['success_rate']:.3f}")
                    sig_rows = app.memory.repair_signature_stats()
                    if sig_rows:
                        print("By failure signature:")
                        for row in sig_rows:
                            print(f"  {row['signature']:<36} {row['strategy']:<18} "
                                  f"repairs={row['repairs']:<4} "
                                  f"successes={row['successes']:<4} "
                                  f"rate={row['success_rate']:.3f}")
    finally:
        app.close()
    return 0


def _lease_interval(lease_seconds: float, rng: random.Random | None = None) -> float:
    """Heartbeat interval with jitter to avoid synchronized renewals across workers."""
    generator = rng or random
    base = max(0.02, float(lease_seconds) / 3.0)
    return base * (0.8 + 0.4 * generator.random())


class _JobLease:
    """Background heartbeat that keeps a claimed job lease alive while work runs."""

    def __init__(self, store: Store, job_id: int, owner: str, lease_seconds: float):
        self.store = store
        self.job_id = job_id
        self.owner = owner
        self.lease_seconds = max(0.05, float(lease_seconds))
        self.lost = False
        self.heartbeat_failures = 0
        self.heartbeat_warning = False
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def __enter__(self) -> "_JobLease":
        self._thread.start()
        return self

    def __exit__(self, *exc_info: Any) -> None:
        self._stop.set()
        self._thread.join(timeout=1.0)

    def _run(self) -> None:
        interval = _lease_interval(self.lease_seconds)
        while not self._stop.wait(interval):
            error = ""
            try:
                ok = self.store.heartbeat_job(self.job_id, self.owner, self.lease_seconds)
                if not ok:
                    error = "heartbeat rejected (lease owner or status changed)"
            except Exception as exc:  # transient store errors must not lose the job
                ok = False
                error = f"{type(exc).__name__}: {exc}"
            if ok:
                self.heartbeat_failures = 0
                continue
            try:
                result = self.store.record_heartbeat_failure(self.job_id, self.owner, error)
            except Exception:
                self.heartbeat_failures += 1
                continue
            self.heartbeat_failures = int(result.get("heartbeat_failures",
                                                     self.heartbeat_failures + 1))
            if result.get("warning"):
                self.heartbeat_warning = True


def _wait_for_idle_job(store: Store, owner: str, lease_seconds: float,
                       idle_sleep: float, idle_timeout: float,
                       should_stop: Any = None) -> dict[str, Any] | None:
    """Poll an empty queue with a fixed sleep instead of a busy loop."""
    deadline = time.monotonic() + max(0.0, float(idle_timeout))
    while True:
        if should_stop is not None and should_stop():
            return None
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None
        time.sleep(min(float(idle_sleep), remaining))
        if should_stop is not None and should_stop():
            return None
        job = store.claim_next_job(owner, lease_seconds=lease_seconds)
        if job is not None:
            return job
        if time.monotonic() >= deadline:
            return None


def _install_sigterm_handler() -> tuple[dict[str, bool], dict[int, Any]]:
    """Treat SIGTERM as a cooperative stop request instead of abrupt exit."""
    state = {"requested": False}
    previous: dict[int, Any] = {}
    if threading.current_thread() is threading.main_thread():
        def handle_termination(_signum: int, _frame: Any) -> None:
            state["requested"] = True

        try:
            previous[signal.SIGTERM] = signal.getsignal(signal.SIGTERM)
            signal.signal(signal.SIGTERM, handle_termination)
        except (ValueError, OSError):
            previous.pop(signal.SIGTERM, None)
    return state, previous


def _restore_signal_handlers(previous: dict[int, Any]) -> None:
    for sig, handler in previous.items():
        try:
            signal.signal(sig, handler)
        except (ValueError, OSError):
            continue


def cmd_queue(args: argparse.Namespace) -> int:
    if args.queue_command == "add":
        store = Store((Path(args.home) if args.home else default_home()) / "agentlab.db")
        try:
            scheduled_at = parse_schedule_time(args.at) if getattr(args, "at", None) else None
            if args.batch is not None:
                try:
                    if args.batch == "-":
                        raw = sys.stdin.read()
                    else:
                        raw = Path(args.batch).expanduser().read_text(encoding="utf-8")
                except OSError as exc:
                    raise ValueError(f"cannot read batch file: {exc}") from exc
                items: list[dict[str, Any]] = []
                for lineno, line in enumerate(raw.splitlines(), start=1):
                    if not line.strip():
                        continue
                    try:
                        item = json.loads(line)
                    except json.JSONDecodeError as exc:
                        raise ValueError(f"batch line {lineno}: invalid JSON: {exc.msg}") from exc
                    if not isinstance(item, dict):
                        raise ValueError(f"batch line {lineno}: expected a JSON object")
                    item_goal = item.get("goal")
                    if not isinstance(item_goal, str) or not item_goal.strip():
                        raise ValueError(
                            f"batch line {lineno}: missing non-empty string 'goal'")
                    item_label = item.get("label", args.label)
                    if item_label is not None and not isinstance(item_label, str):
                        raise ValueError(f"batch line {lineno}: label must be a string")
                    item_priority = item.get("priority", args.priority)
                    if isinstance(item_priority, bool) or not isinstance(item_priority, int):
                        raise ValueError(f"batch line {lineno}: priority must be an integer")
                    items.append({"goal": item_goal.strip(), "label": item_label,
                                  "priority": item_priority})
                if not items:
                    raise ValueError("batch file is empty")
                result = store.enqueue_batch(items, scheduled_at=scheduled_at,
                                             priority=args.priority)
                if args.json:
                    _print_json(result)
                else:
                    print(f"Queued {result['created']} job(s), deduplicated "
                          f"{result['deduped']} duplicate(s)")
                return 0
            if args.goal is not None or args.goal_file is not None:
                if args.goal_file is not None:
                    if args.goal_file == "-":
                        goal = sys.stdin.read().strip()
                    else:
                        goal = Path(args.goal_file).expanduser().read_text(encoding="utf-8").strip()
                    if not goal:
                        raise ValueError("goal file is empty")
                else:
                    goal = args.goal
                job_id = store.enqueue_job("run", {"goal": goal}, dedupe=True,
                                           label=args.label, scheduled_at=scheduled_at,
                                           priority=args.priority)
            else:
                if store.get_task(args.resume_task) is None:
                    _error(f"Unknown task: {args.resume_task}")
                    return EXIT_ERROR
                job_id = store.enqueue_job("resume", {"task_id": args.resume_task},
                                           dedupe=True, label=args.label,
                                           scheduled_at=scheduled_at,
                                           priority=args.priority)
            if args.json:
                _print_json({"job_id": job_id, "status": "queued",
                             "priority": args.priority})
            else:
                print(f"Queued job {job_id}")
        finally:
            store.close()
        return 0
    if args.queue_command == "export":
        store = Store((Path(args.home) if args.home else default_home()) / "agentlab.db")
        try:
            snapshot = store.export_open_jobs()
        finally:
            store.close()
        dest = validate_io_path(args.path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            dest.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False),
                            encoding="utf-8")
        except OSError as exc:
            raise ValueError(f"cannot write queue export: {exc}") from exc
        result = {"path": str(dest), "jobs": len(snapshot["jobs"]),
                  "bytes": dest.stat().st_size}
        if args.json:
            _print_json(result)
        else:
            print(f"Exported {result['jobs']} open job(s) to {result['path']}")
        return 0
    if args.queue_command == "import":
        src = validate_io_path(args.path)
        raw = read_json_file(src, max_bytes=20_000_000, label="queue import")
        if not isinstance(raw, dict):
            raise ValueError("queue import must be a JSON object")
        store = Store((Path(args.home) if args.home else default_home()) / "agentlab.db")
        try:
            result = store.import_open_jobs(raw)
        finally:
            store.close()
        result["path"] = str(src)
        if args.json:
            _print_json(result)
        else:
            print(f"Imported {result['imported']} open job(s), skipped {result['skipped']} "
                  f"duplicate(s), remapped {result['remapped']} id(s) from {result['path']}")
        return 0
    if args.queue_command == "schedule":
        store = Store((Path(args.home) if args.home else default_home()) / "agentlab.db")
        try:
            at_epoch = parse_schedule_time(args.at)
            job = store.schedule_job(args.job_id, at_epoch)
        finally:
            store.close()
        if args.json:
            _print_json(job)
        else:
            print(f"Scheduled job {job['id']} at {format_schedule_time(job['scheduled_at'])}")
        return 0
    if args.queue_command == "list":
        store = Store((Path(args.home) if args.home else default_home()) / "agentlab.db")
        try:
            jobs = store.list_jobs(limit=args.limit, status=args.status, kind=args.kind,
                                   sort=args.sort, has_error=args.has_error, label=args.label)
            if args.json:
                _print_json(jobs)
            else:
                now_epoch = time.time()
                for job in jobs:
                    dead = " dead=1" if job.get("dead_letter") else ""
                    print(f"#{job['id']} {job['kind']:<6} {job['status']:<9} "
                          f"priority={job.get('priority', 0)} "
                          f"attempts={job['attempts']} label={job.get('label') or '-'} "
                          f"task={job['result_task_id'] or '-'}{dead} "
                          f"error={(job['error'] or '')[:70]}")
                    if args.verbose:
                        expires = job.get("lease_expires_at")
                        owner = job.get("lease_owner") or "-"
                        if expires is None:
                            expires_text, lease_state = "-", "-"
                        else:
                            expired = job["status"] == "running" and float(expires) < now_epoch
                            expires_text = f"{float(expires):.3f}"
                            lease_state = "expired" if expired else "active"
                        print(f"    lease_owner={owner} lease_expires_at={expires_text} "
                              f"lease_state={lease_state}")
                        print(f"    failures={job.get('failures', 0)} "
                              f"dead_letter={bool(job.get('dead_letter'))} "
                              f"heartbeat_failures={job.get('heartbeat_failures', 0)}")
                        if job.get("scheduled_at") is not None:
                            print(f"    scheduled_at={format_schedule_time(job['scheduled_at'])}")
        finally:
            store.close()
        return 0
    if args.queue_command == "stats":
        store = Store((Path(args.home) if args.home else default_home()) / "agentlab.db")
        try:
            stats = store.job_stats()
            if args.json:
                _print_json(stats)
            else:
                print(f"Jobs total: {stats['total']}  attempts: {stats['total_attempts']} "
                      f"max={stats['max_attempts']}  expired_leases={stats['expired_leases']}")
                print("By status: " + ", ".join(
                    f"{key}={value}" for key, value in stats["by_status"].items()))
                print("By kind: " + (", ".join(
                    f"{key}={value}" for key, value in stats["by_kind"].items()) or "-"))
                if stats["by_label"]:
                    print("By label: " + ", ".join(
                        f"{key}={value}" for key, value in stats["by_label"].items()))
                if args.by_day:
                    for row in stats["by_day"]:
                        print(f"  {row['day']}  jobs={row['count']}")
        finally:
            store.close()
        return 0
    if args.queue_command == "events":
        store = Store((Path(args.home) if args.home else default_home()) / "agentlab.db")
        try:
            if store.get_job(args.job_id) is None:
                _error(f"unknown job: {args.job_id}")
                return EXIT_ERROR
            events = store.list_job_events(args.job_id, limit=args.limit)
        finally:
            store.close()
        if args.json:
            _print_json({"job_id": args.job_id, "events": events})
        else:
            for event in events:
                data = event["data"]
                print(f"{event['created_at']}  {event['event_type']:<18} {data}")
        return 0
    if args.queue_command in ("retry", "cancel"):
        store = Store((Path(args.home) if args.home else default_home()) / "agentlab.db")
        try:
            if args.queue_command == "retry":
                if args.all_failed:
                    if not args.dry_run:
                        _confirm(args, "Requeue all failed jobs?")
                    count = store.retry_failed_jobs(dry_run=args.dry_run)
                    verb = "Would requeue" if args.dry_run else "Requeued"
                    print(f"{verb} {count} failed job(s)")
                    return 0
                if args.dry_run:
                    raise ValueError("--dry-run requires --all-failed")
                if args.job_id is None:
                    raise ValueError("retry needs a job_id or --all-failed")
                job = store.retry_job(args.job_id)
                print(f"Requeued job {job['id']} (status={job['status']})")
            else:
                if args.all_queued:
                    _confirm(args, "Cancel all queued jobs?")
                    count = store.cancel_queued_jobs()
                    print(f"Cancelled {count} queued job(s)")
                    return 0
                if args.job_id is None:
                    raise ValueError("cancel needs a job_id or --all-queued")
                job = store.cancel_job(args.job_id)
                if job["status"] == "running":
                    print(f"Cancel requested for running job {job['id']}")
                else:
                    print(f"Cancelled job {job['id']} ({job['status']})")
        finally:
            store.close()
        return 0
    if args.queue_command == "purge":
        if not args.dry_run:
            _confirm(args, f"Purge {args.status} jobs older than {args.older_than_days:g} day(s)?")
        store = Store((Path(args.home) if args.home else default_home()) / "agentlab.db")
        try:
            count = store.purge_jobs(status=args.status, older_than_days=args.older_than_days,
                                     dry_run=args.dry_run)
            if args.json:
                _print_json({"status": args.status, "older_than_days": args.older_than_days,
                             "dry_run": bool(args.dry_run), "count": count})
            else:
                verb = "Would purge" if args.dry_run else "Purged"
                print(f"{verb} {count} {args.status} job(s) older than {args.older_than_days:g} day(s)")
        finally:
            store.close()
        return 0
    # queue work
    config = _load_cli_config(args)
    app = AgentLab(args.home, seed=args.seed, offline_only=args.offline_only,
                   env=_effective_env(config))
    owner = f"{socket.gethostname()}:{os.getpid()}:{secrets.token_hex(4)}"
    lease_seconds = float(args.lease_seconds)
    idle_sleep = float(args.idle_sleep)
    idle_timeout = float(args.idle_timeout)
    if idle_sleep < 0:
        raise ValueError("idle_sleep must not be negative")
    if idle_timeout < 0:
        raise ValueError("idle_timeout must not be negative")
    webhook_url = (getattr(args, "webhook_url", None)
                   or os.environ.get("AGENTLAB_WEBHOOK_URL", "").strip() or None)
    until_done = bool(getattr(args, "until_done", False))
    time_limit = float(getattr(args, "time_limit", 0.0))
    if time_limit < 0:
        raise ValueError("time_limit must not be negative")
    dead_letter_after = int(getattr(args, "dead_letter_after", 3))
    if dead_letter_after < 1:
        raise ValueError("dead_letter_after must be a positive integer")
    started_at = time.monotonic()
    deadline = started_at + time_limit if time_limit > 0 else None
    stop_state, previous_handlers = _install_sigterm_handler()
    processed = 0
    any_failed = False
    lease_state = {"lost": False}
    try:
        profile = _selected_profile(args, app.store)
        while True:
            if stop_state["requested"]:
                break
            if not until_done and processed >= args.limit:
                break
            if deadline is not None and time.monotonic() >= deadline:
                break
            job = app.store.claim_next_job(owner, lease_seconds=lease_seconds)
            if job is None:
                if until_done:
                    break
                if idle_sleep <= 0:
                    break
                job = _wait_for_idle_job(
                    app.store, owner, lease_seconds, idle_sleep, idle_timeout,
                    should_stop=lambda: stop_state["requested"])
                if job is None:
                    break
            processed += 1
            job_id = job["id"]
            with _JobLease(app.store, job_id, owner, lease_seconds) as lease:
                def cancel_check(current_job_id: int = job_id) -> bool:
                    if stop_state["requested"]:
                        return True
                    return app.store.is_cancel_requested(current_job_id)

                def finish(status: str, **extra: Any) -> bool:
                    ok = app.store.update_job(job_id, status, owner=owner,
                                              dead_letter_after=dead_letter_after, **extra)
                    if not ok:
                        lease_state["lost"] = True
                        print(f"job {job_id}: lease lost, result not recorded", file=sys.stderr)
                        print("Next: agentlab queue list --verbose, then agentlab queue work "
                              "--until-done", file=sys.stderr)
                    elif webhook_url:
                        current = app.store.get_job(job_id) or job
                        delivery = post_job_event(
                            webhook_url, current, status=status,
                            task_id=extra.get("result_task_id"), error=extra.get("error"))
                        if not delivery["ok"]:
                            print(f"job {job_id}: webhook failed: {delivery['error']}",
                                  file=sys.stderr)
                    return ok

                try:
                    if job["kind"] == "run":
                        # Deterministic task id makes replay after a crash idempotent:
                        # an existing task is continued instead of running a second time.
                        task_id = job.get("result_task_id") or f"job_{job_id}"
                        existing = app.store.get_task(task_id)
                        if existing is None:
                            budget = _effective_budget(args, config, profile)
                            run_policy = _effective_policy(app, config, profile)
                            row = app.run(job["payload"]["goal"], budget=budget,
                                          policy=run_policy, task_id=task_id,
                                          cancel_check=cancel_check)
                        elif existing["status"] == "completed":
                            if finish("done", result_task_id=task_id):
                                print(f"job {job_id}: task {task_id} already completed")
                            continue
                        else:
                            row = app.resume(task_id, cancel_check=cancel_check,
                                             **_budget_kwargs(args, resume=True))
                    else:
                        task_id = job["payload"]["task_id"]
                        existing = app.store.get_task(task_id)
                        if existing is None:
                            raise ValueError(f"unknown task: {task_id}")
                        if existing["status"] == "completed":
                            if finish("done", result_task_id=task_id):
                                print(f"job {job_id}: task {task_id} already completed")
                            continue
                        row = app.resume(task_id, cancel_check=cancel_check,
                                         **_budget_kwargs(args, resume=True))
                except (AgentLabError, ValueError) as exc:
                    any_failed = True
                    if finish("failed", error=str(exc)):
                        current = app.store.get_job(job_id) or {}
                        dead = " [dead-letter]" if current.get("dead_letter") else ""
                        print(f"job {job_id} failed: {exc}{dead}")
                    continue
                task_id = row["id"]
                status = row["status"]
                if status == "completed":
                    if finish("done", result_task_id=task_id):
                        print(f"job {job_id} done: task {task_id} completed")
                elif status == "paused":
                    error = row.get("error") or ""
                    if "cancelled by user" in error:
                        if finish("cancelled", result_task_id=task_id, error="cancelled by user"):
                            print(f"job {job_id} cancelled: task {task_id}")
                        continue
                    finish("paused", result_task_id=task_id, error=error)
                    requeue = (("step slice" in error or "time slice" in error)
                               and not app.store.has_queued_resume(task_id))
                    if requeue:
                        app.store.enqueue_job("resume", {"task_id": task_id}, dedupe=True)
                    print(f"job {job_id} paused: task {task_id} ({error})"
                          + (" [requeued]" if requeue else ""))
                    if not requeue:
                        print(f"Next: {_next_step_hint(error)}")
                else:
                    any_failed = True
                    if finish("failed", result_task_id=task_id,
                              error=row.get("error") or "task failed"):
                        current = app.store.get_job(job_id) or {}
                        dead = " [dead-letter]" if current.get("dead_letter") else ""
                        print(f"job {job_id} failed: task {task_id}: "
                              f"{(row.get('error') or '')[:120]}{dead}")
                if lease.lost:
                    any_failed = True
                    lease_state["lost"] = True
    finally:
        _restore_signal_handlers(previous_handlers)
        app.close()
    if lease_state["lost"]:
        return EXIT_LEASE_LOST
    return EXIT_ERROR if any_failed else EXIT_SUCCESS


def cmd_evolve(args: argparse.Namespace) -> int:
    home = Path(args.home).expanduser() if args.home else default_home()
    result = run_evolution(home, seed=args.seed, split=args.split,
                           max_candidates=args.candidates, repeats=args.repeats,
                           timeout_s=args.timeout, verbose=not args.json)
    if args.out:
        path = Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    if args.json:
        _print_json(result)
    else:
        print(f"Active policy: {result['active_policy']}")
        fm = result["final_metrics"]
        print(f"Dev metrics: success={fm['success_rate']:.3f} quality={fm['mean_quality']:.3f} "
              f"tokens/task={fm['tokens_per_task']:.1f} latency_ms={fm['mean_wall_ms']:.1f} "
              f"median_latency_ms={fm.get('median_wall_ms', fm['mean_wall_ms']):.1f} "
              f"repeats={result.get('repeats', 1)}")
    return 0


def _parse_seeds(raw: str) -> list[int]:
    seeds: list[int] = []
    for piece in str(raw).split(","):
        piece = piece.strip()
        if not piece:
            continue
        try:
            seeds.append(int(piece))
        except ValueError as exc:
            raise ValueError(f"invalid seed: {piece!r}") from exc
    if not seeds:
        raise ValueError("--seeds needs at least one integer seed")
    return list(dict.fromkeys(seeds))


def _parse_task_ids(raw: str | None) -> list[str] | None:
    if raw is None:
        return None
    ids = list(dict.fromkeys(piece.strip() for piece in str(raw).split(",") if piece.strip()))
    if not ids:
        raise ValueError("--only needs at least one task id")
    return ids


def cmd_benchmark(args: argparse.Namespace) -> int:
    if args.seeds and args.compare:
        raise ValueError("--compare cannot be combined with --seeds")
    if args.seeds and args.jsonl:
        raise ValueError("--jsonl cannot be combined with --seeds")
    only = _parse_task_ids(getattr(args, "only", None))
    if args.seeds:
        seeds = _parse_seeds(args.seeds)
        out_path = args.out
        if out_path == "benchmarks/results/benchmark.json":
            out_path = "benchmarks/results/benchmark_multiseed.json"
        result = run_multi_seed_benchmark(
            seeds=seeds, repeats=args.repeats, split=args.split,
            evolution_candidates=args.candidates, out_path=out_path, md_path=args.md,
            only=only, task_timeout_s=args.task_timeout, total_timeout_s=args.total_timeout,
        )
        if args.json:
            _print_json(result)
        else:
            print(f"Multi-seed benchmark split={args.split} seeds={seeds} "
                  f"repeats={args.repeats} total_runs={result['meta'].get('total_runs', 0)}")
            print(f"{'system':<18} {'metric':<22} {'mean':>10} {'std':>10} "
                  f"{'ci95':>22} {'runs':>6}")
            for name, data in result["variance"]["systems"].items():
                for metric, cell in data["metrics"].items():
                    lo, hi = cell["ci95"]
                    print(f"{name:<18} {metric:<22} {cell['mean']:>10.4f} "
                          f"{cell['std']:>10.4f} {f'[{lo:.4f}, {hi:.4f}]':>22} "
                          f"{data.get('runs', 0):>6}")
            if out_path:
                print(f"JSON written: {out_path}")
            if args.md:
                print(f"Markdown written: {args.md}")
        return 0
    result = run_full_benchmark(
        repeats=args.repeats, seed=args.seed, split=args.split,
        include_scalability=not args.skip_scalability, out_path=args.out,
        md_path=args.md, evolution_candidates=args.candidates,
        only=only, task_timeout_s=args.task_timeout, total_timeout_s=args.total_timeout,
        jsonl_path=args.jsonl,
    )
    comparison = None
    if args.compare:
        path = Path(args.compare).expanduser()
        if not path.exists():
            raise ValueError(f"comparison file not found: {path}")
        try:
            previous_data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"comparison file is not valid JSON: {exc}") from exc
        previous = previous_data.get("summaries", previous_data)
        if not isinstance(previous, dict):
            raise ValueError("comparison file has no summaries object")
        comparison = compare_summaries(result["summaries"], previous)
    if args.json:
        payload = {"summaries": result["summaries"], "evolution": result["evolution"],
                   "meta": result["meta"],
                   "permutation_tests": result.get("permutation_tests")}
        if comparison is not None:
            payload["comparison"] = comparison
        _print_json(payload)
    else:
        print(f"Benchmark split={args.split} tasks={result['meta']['task_count']} repeats={args.repeats}")
        print(f"Evolved policy: {result['evolution']['active_policy']}")
        print(f"{'system':<18} {'success':>8} {'quality':>8} {'tok/task':>9} {'err':>7} {'wall_ms':>9}")
        for name, s in result["summaries"].items():
            print(f"{name:<18} {s['success_rate']:>8.3f} {s['mean_quality']:>8.3f} "
                  f"{s['mean_tokens_per_task']:>9.1f} {s['error_rate']:>7.3f} {s['mean_wall_ms']:>9.2f}")
        permutation = result.get("permutation_tests")
        if permutation:
            for pair in permutation.get("pairs", []):
                print(f"permutation {pair.get('first')}/{pair.get('second')}: "
                      f"diff={float(pair.get('observed_diff', 0.0)):+.4f} "
                      f"p={float(pair.get('p_value', 1.0)):.4f} "
                      f"bonferroni={'sig' if pair.get('significant_bonferroni') else 'ns'}")
            print(permutation.get("multiple_testing_note", ""))
        if comparison is not None:
            for row in comparison["rows"]:
                print(f"compare {row['system']}: success {row['success_delta']:+.3f} "
                      f"quality {row['quality_delta']:+.3f} "
                      f"tokens {row['tokens_delta_pct']:+.2f}% "
                      f"{'OK' if row['ok'] else 'REGRESSION'}")
            print("Comparison: " + ("regressions found: " + "; ".join(comparison["regressions"])
                                    if comparison["regressions"] else "ok"))
        if args.out:
            print(f"JSON written: {args.out}")
        if args.md:
            print(f"Markdown written: {args.md}")
        if args.jsonl:
            print(f"JSONL records written: {args.jsonl}")
    return 1 if comparison is not None and not comparison["ok"] else 0


def cmd_benchmark_online(args: argparse.Namespace) -> int:
    result = run_online_benchmark(
        base_url=args.base_url or "", model=args.model or "", repeats=args.repeats,
        seed=args.seed, include_freetext=not args.skip_freetext, out_path=args.out,
        md_path=args.md, timeout_s=args.timeout,
        prompt_cost_per_1k=args.prompt_cost_per_1k,
        completion_cost_per_1k=args.completion_cost_per_1k,
        model_meta={"file": args.model_file, "sha256": args.model_sha256,
                    "runtime": args.runtime},
        progress=(lambda msg: print(msg, flush=True)),
    )
    if args.json:
        _print_json({"summaries": result["summaries"], "subsets": result["subsets"],
                     "meta": result["meta"]})
    else:
        print(f"Online benchmark model={result['meta']['model']} "
              f"tasks={result['meta']['task_count']} repeats={args.repeats}")
        print(f"{'system':<18} {'success':>8} {'quality':>8} {'tok/task':>9} "
              f"{'err':>7} {'wall_ms':>10} {'cost_usd':>10}")
        for name, s in result["summaries"].items():
            print(f"{name:<18} {s['success_rate']:>8.3f} {s['mean_quality']:>8.3f} "
                  f"{s['mean_tokens_per_task']:>9.1f} {s['error_rate']:>7.3f} "
                  f"{s['mean_wall_ms']:>10.1f} {s['total_cost_usd']:>10.6f}")
        if args.out:
            print(f"JSON written: {args.out}")
        if args.md:
            print(f"Markdown written: {args.md}")
    return 0


def cmd_stress(args: argparse.Namespace) -> int:
    try:
        parts = tuple(int(x) for x in args.parts.split(",") if x.strip())
        widths = tuple(int(x) for x in args.parallel.split(",") if x.strip())
    except ValueError:
        _error("parts and parallel must be comma-separated integers")
        return EXIT_ERROR
    result = run_scalability(parts=parts, parallel=widths, repeats=args.repeats, seed=args.seed)
    if args.out:
        path = Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    if args.json:
        _print_json(result["summary"])
    else:
        for width, summary in result["summary"].items():
            print(f"parallel={width} success={summary['success_rate']:.3f} "
                  f"mean_tokens={summary['mean_tokens']:.1f} mean_wall_ms={summary['mean_wall_ms']:.2f}")
            for count, item in summary["by_parts"].items():
                print(f"  parts={count:>2} success={item['success_rate']:.2f} "
                      f"tokens={item['mean_tokens']:.1f} wall_ms={item['mean_wall_ms']:.2f}")
    return 0


def cmd_policy(args: argparse.Namespace) -> int:
    home = Path(args.home).expanduser() if args.home else default_home()
    if args.policy_command == "reset":
        store = Store(home / "agentlab.db")
        try:
            store.set_active_policy(Policy())
        finally:
            store.close()
        print(f"Active policy reset to default: {Policy().to_dict()}")
        return 0
    app = AgentLab(args.home, offline_only=True)
    try:
        data = {
            "active_policy": app.active_policy.to_dict(),
            "router": app.router.describe(),
            "prompt_stats": app.store.get_prompt_stats(),
            "model_stats": app.store.get_model_stats(),
            "experiments": len(app.store.list_experiments()),
        }
        if args.json:
            _print_json(data)
        else:
            print(f"Home: {app.home}")
            print(f"Active policy: {data['active_policy']}")
            print("Models:")
            for profile in data["router"]:
                print(f"  - {profile['name']}: quality={profile['quality']} "
                      f"cost/1k={profile['prompt_cost_per_1k']}/{profile['completion_cost_per_1k']} "
                      f"general={profile['general_purpose']} provider={profile['provider']}")
            print(f"Prompt trials: {sum(r['trials'] for r in data['prompt_stats'])}; "
                  f"experiments stored: {data['experiments']}")
    finally:
        app.close()
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    home = Path(args.home).expanduser() if args.home else default_home()
    db_path = home / "agentlab.db"
    existed = db_path.exists()
    if existed and getattr(args, "force", False):
        _confirm(args, f"Reinitialize AgentLab home {home}? Existing database is replaced.")
        for suffix in ("", "-wal", "-shm"):
            sidecar = Path(str(db_path) + suffix)
            if sidecar.exists():
                sidecar.unlink()
        existed = False
    app = AgentLab(args.home, offline_only=True)
    try:
        if existed:
            print("Already initialized (pass --force to reinitialize; data kept).")
        print(f"AgentLab home: {app.home}")
        print(f"Database: {app.store.path}")
        print(f"Active policy: {app.active_policy.to_dict()}")
        print(f"Models: {[p['name'] for p in app.router.describe()]}")
    finally:
        app.close()
    return 0


def cmd_backup(args: argparse.Namespace) -> int:
    home = Path(args.home).expanduser() if args.home else default_home()
    store = Store(home / "agentlab.db")
    try:
        dest = store.backup(validate_io_path(args.path))
        print(f"Backup written: {dest}")
    finally:
        store.close()
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    example = getattr(args, "example", None)
    goal_text = args.goal or example
    if goal_text and args.kind:
        raise ValueError("verify accepts --goal/example or --kind, not both")
    if args.goal and example:
        raise ValueError("verify accepts a positional example or --goal, not both")
    if goal_text:
        plan = plan_structured(goal_text)
        if len(plan.subtasks) != 1 or plan.subtasks[0].kind == "synthesize":
            raise ValueError("goal produced multiple subtasks; use --kind and --inputs for one check")
        subtask = plan.subtasks[0]
    elif args.kind:
        if args.kind not in registered_verifiers() or args.kind == "synthesize":
            raise ValueError(f"unknown verifier kind: {args.kind}")
        if args.inputs:
            try:
                inputs = json.loads(args.inputs)
            except json.JSONDecodeError as exc:
                raise ValueError(f"--inputs must be valid JSON: {exc.msg}") from exc
        else:
            inputs = {}
        if not isinstance(inputs, dict):
            raise ValueError("--inputs must be a JSON object")
        subtask = Subtask(id="check", title="Verifier check", kind=args.kind,
                          instruction=goal_text or args.kind, inputs=inputs)
    else:
        raise ValueError("verify needs --goal or --kind (or a positional example)")
    answer = args.answer
    if answer is None:
        try:
            answer = input("Answer: ")
        except EOFError:
            answer = ""
        if not answer.strip():
            raise ValueError("answer is required; pass --answer or type it interactively")
    result = verify_subtask(subtask, answer)
    if args.json:
        _print_json({"kind": subtask.kind, "passed": result.passed,
                     "score": result.score, "message": result.message})
    else:
        print(f"{'PASS' if result.passed else 'FAIL'}: {result.message}")
    return 0 if result.passed else 1


def cmd_db(args: argparse.Namespace) -> int:
    home = Path(args.home).expanduser() if args.home else default_home()
    if args.db_command == "vacuum":
        _confirm(args, "Compact the SQLite database?")
        store = Store(home / "agentlab.db")
        try:
            result = store.vacuum()
        finally:
            store.close()
        if args.json:
            _print_json(result)
        else:
            print(f"Vacuumed database: {result['size_before']} -> {result['size_after']} bytes "
                  f"(integrity={result['integrity']})")
        return 0 if result["integrity"] == "ok" else 1
    if args.db_command == "retain":
        values = (args.attempts_days, args.events_days, args.job_events_days,
                  args.knowledge_days)
        if all(float(value) <= 0 for value in values):
            raise ValueError("retain needs at least one positive --*-days value")
        if not args.dry_run:
            _confirm(args, "Prune records older than the configured retention?")
        store = Store(home / "agentlab.db")
        try:
            result = store.prune_retention(
                attempts_days=args.attempts_days, events_days=args.events_days,
                job_events_days=args.job_events_days,
                knowledge_days=args.knowledge_days, dry_run=args.dry_run)
            if args.vacuum and not args.dry_run:
                result["vacuum"] = store.vacuum()
        finally:
            store.close()
        if args.json:
            _print_json(result)
        else:
            verb = "Would prune" if args.dry_run else "Pruned"
            deleted = result["deleted"]
            print(f"{verb} {result['total']} row(s): attempts={deleted['attempts']} "
                  f"events={deleted['events']} job_events={deleted['job_events']} "
                  f"knowledge={deleted['knowledge']}")
            if "vacuum" in result:
                print(f"Vacuumed database: {result['vacuum']['size_before']} -> "
                      f"{result['vacuum']['size_after']} bytes "
                      f"(integrity={result['vacuum']['integrity']})")
        return 0
    if args.db_command == "export":
        store = Store(home / "agentlab.db")
        try:
            snapshot = store.export_snapshot()
        finally:
            store.close()
        dest = validate_io_path(args.path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Exported {len(snapshot['tasks'])} tasks and {len(snapshot['jobs'])} jobs to {dest}")
        return 0
    src = validate_io_path(args.path)
    raw = read_json_file(src, label="snapshot import")
    store = Store(home / "agentlab.db")
    try:
        counts = store.import_snapshot(raw)
    finally:
        store.close()
    print(f"Imported {counts['tasks']} tasks and {counts['jobs']} jobs from {src}")
    return 0


def cmd_profile(args: argparse.Namespace) -> int:
    home = Path(args.home).expanduser() if args.home else default_home()
    store = Store(home / "agentlab.db")
    try:
        if args.profile_command == "set":
            existing = store.get_profile(args.name)
            base = existing["budget"] if existing else Budget().to_dict()
            overrides = {key: getattr(args, key) for key in _BUDGET_KEYS
                         if getattr(args, key, None) is not None}
            budget = Budget.from_dict({**base, **overrides})
            if args.policy_json is not None:
                try:
                    raw_policy = json.loads(args.policy_json)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"--policy-json is not valid JSON: {exc.msg}") from exc
                try:
                    policy = Policy.from_dict(raw_policy)
                except ValueError as exc:
                    raise ValueError(f"invalid policy: {exc}") from exc
            elif existing:
                policy = Policy.from_dict(existing["policy"])
            else:
                policy = Policy()
            row = store.save_profile(args.name, budget=budget, policy=policy)
            if args.json:
                _print_json(row)
            else:
                print(f"Stored profile {row['name']}")
        elif args.profile_command == "list":
            rows = store.list_profiles()
            if args.json:
                _print_json(rows)
            elif not rows:
                print("No profiles stored.")
            else:
                for row in rows:
                    budget = row["budget"]
                    print(f"{row['name']}: max_tokens={budget['max_tokens']} "
                          f"max_parallel={budget['max_parallel']} "
                          f"prompt_strategy={row['policy']['prompt_strategy']}")
        elif args.profile_command == "show":
            row = store.get_profile(args.name)
            if row is None:
                _error(f"Unknown profile: {args.name}")
                return EXIT_ERROR
            if args.json:
                _print_json(row)
            else:
                print(f"Profile: {row['name']}")
                print(f"Budget: {row['budget']}")
                print(f"Policy: {row['policy']}")
        elif args.profile_command == "delete":
            if not store.delete_profile(args.name):
                _error(f"Unknown profile: {args.name}")
                return EXIT_ERROR
            print(f"Deleted profile {args.name}")
    finally:
        store.close()
    return 0


def cmd_archive(args: argparse.Namespace) -> int:
    home = Path(args.home).expanduser() if args.home else default_home()
    store = Store(home / "agentlab.db")
    try:
        if args.archive_command == "move":
            if not args.dry_run:
                _confirm(args, "Move old completed tasks to archive and compact the database?")
            result = move_task_archive(
                store, args.path, older_than_days=args.older_than_days,
                status="completed", dry_run=args.dry_run, vacuum=not args.no_vacuum)
            if args.json:
                _print_json(result)
            else:
                verb = "Would move" if args.dry_run else "Moved"
                print(f"{verb} {result['tasks']} completed task(s) to {result['path']} "
                      f"(size {result['size_before']} -> {result['size_after']} bytes)")
        elif args.archive_command == "export":
            result = export_task_archive(
                store, args.path, older_than_days=args.older_than_days,
                status=args.status)
            if args.json:
                _print_json(result)
            else:
                print(f"Exported {result['tasks']} task(s) to {result['path']}")
        else:
            result = import_task_archive(store, args.path)
            if args.json:
                _print_json(result)
            else:
                print(f"Imported {result['tasks']} task(s), {result['subtasks']} subtask(s), "
                      f"{result['attempts']} attempt(s), {result['events']} event(s) "
                      f"from {result['path']}")
    finally:
        store.close()
    return 0


QUICKSTART_GOAL = "What is 6 * 7?"
QUICKSTART_TASK_ID = "quickstart_demo"


def cmd_quickstart(args: argparse.Namespace) -> int:
    app = AgentLab(args.home, offline_only=True)
    try:
        existing = app.store.get_task(QUICKSTART_TASK_ID)
        if existing is None:
            task = app.run(QUICKSTART_GOAL, task_id=QUICKSTART_TASK_ID)
        elif existing["status"] == "completed":
            task = existing
        else:
            task = app.resume(QUICKSTART_TASK_ID)
        data = {
            "home": str(app.home),
            "database": str(app.store.path),
            "task_id": task["id"],
            "status": task["status"],
            "answer": task.get("answer"),
            "next_steps": [
                'agentlab run "What is 6 * 7?"',
                "agentlab status",
                'agentlab queue add --goal "What is 6 * 7?"',
            ],
        }
        if args.json:
            _print_json(data)
        else:
            print("Quickstart complete (offline).")
            print(f"Home: {data['home']}")
            print(f"Database: {data['database']}")
            print(f"First run: {data['task_id']} status={data['status']} answer={data['answer']}")
            print("Next steps:")
            for step in data["next_steps"]:
                print(f"  {step}")
        return 0 if task["status"] == "completed" else 1
    finally:
        app.close()


def cmd_version(args: argparse.Namespace) -> int:
    import sqlite3
    data = {
        "agentlab": __version__,
        "python": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        "sqlite": sqlite3.sqlite_version,
    }
    if args.json:
        _print_json(data)
    else:
        print(f"agentlab {data['agentlab']} (Python {data['python']}, SQLite {data['sqlite']})")
    return 0


def cmd_models(args: argparse.Namespace) -> int:
    app = AgentLab(args.home)
    try:
        results = check_models(app.router)
    finally:
        app.close()
    ok = all(item["ok"] for item in results)
    if args.json:
        _print_json({"ok": ok, "models": results})
    else:
        for item in results:
            status = "ok" if item["ok"] else "FAIL"
            line = f"[{status}] {item['profile']} latency_ms={item['latency_ms']:.3f}"
            if not item["ok"]:
                line += f" error={item['error']}"
            print(line)
        print(f"Models check: {'ok' if ok else 'problems found'}")
    return 0 if ok else 1


def _doctor_fix(home: Path) -> list[str]:
    """Repair missing home, old jobs columns and WAL sidecars without deleting data."""
    actions: list[str] = []
    if not home.exists():
        home.mkdir(parents=True, exist_ok=True)
        actions.append(f"created home directory: {home}")
    db_path = home / "agentlab.db"
    missing: list[str] = []
    if db_path.exists():
        try:
            conn = sqlite3.connect(str(db_path))
            try:
                columns = {row[1] for row in conn.execute("PRAGMA table_info(jobs)")}
            finally:
                conn.close()
        except sqlite3.Error as exc:
            raise ValueError(f"cannot inspect database: {exc}") from exc
        required = ("lease_owner", "lease_expires_at", "attempts", "cancel_requested",
                    "label", "scheduled_at")
        missing = [name for name in required if name not in columns]
    wal_path = Path(str(db_path) + "-wal")
    had_wal = wal_path.exists() and wal_path.stat().st_size > 0
    store = Store(db_path)
    try:
        store.checkpoint_wal()
        if missing:
            actions.append("added missing jobs columns: " + ", ".join(missing))
        if had_wal:
            actions.append("checkpointed WAL sidecar")
        integrity = store.integrity_check()
        if integrity != "ok":
            raise ValueError(f"database integrity check failed: {integrity}")
    finally:
        store.close()
    return actions


def cmd_doctor(args: argparse.Namespace) -> int:
    if getattr(args, "sandbox_probe", False):
        from .tools import sandbox_isolation
        try:
            mode = sandbox_isolation()
            ok = mode in ("namespace", "process", "strict")
            detail = f"active mode: {mode}"
            payload = {"ok": ok, "mode": mode, "sandbox_mode": mode,
                       "sandbox": mode, "detail": detail, "reason": detail}
        except Exception as exc:  # noqa: BLE001
            mode = "unavailable"
            ok = False
            payload = {"ok": ok, "mode": mode, "sandbox_mode": mode,
                       "sandbox": mode, "detail": str(exc), "reason": str(exc)}
        if args.json:
            _print_json(payload)
        else:
            print(f"Sandbox mode: {mode}")
            print(f"Reason: {payload['reason']}")
        return 0 if ok else 1
    if getattr(args, "env", False):
        entries = [
            {"name": name, "value": redact_env_value(name, os.environ[name])}
            for name in sorted(os.environ) if name.startswith("AGENTLAB_")
        ]
        if args.json:
            _print_json({"env": entries})
        elif not entries:
            print("No AGENTLAB_* variables are set.")
        else:
            for item in entries:
                print(f"{item['name']}={item['value']}")
        return 0
    home = Path(args.home).expanduser() if args.home else default_home()
    fix_actions: list[str] | None = None
    if getattr(args, "fix", False):
        fix_actions = _doctor_fix(home)
    checks: list[dict[str, Any]] = []

    def add(name: str, ok: bool, detail: str) -> None:
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    add("python", sys.version_info >= (3, 10),
        f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro} (requires >= 3.10)")
    try:
        home.mkdir(parents=True, exist_ok=True)
        probe = home / f".write-probe-{os.getpid()}"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        add("home", True, f"writable: {home}")
    except OSError as exc:
        add("home", False, f"not writable: {home} ({exc})")
    try:
        app = AgentLab(args.home, offline_only=True)
    except Exception as exc:  # noqa: BLE001
        add("database", False, f"cannot open store: {exc}")
        app = None
    if app is not None:
        try:
            integrity = app.store.integrity_check()
            add("database", integrity == "ok", f"{app.store.path} quick_check={integrity}")
            names = [profile["name"] for profile in app.router.describe()]
            add("offline_backend", "offline-v1" in names, f"models={names}")
            stats = app.store.job_stats()
            add("queue", stats["expired_leases"] == 0,
                f"total={stats['total']} expired_leases={stats['expired_leases']}")
            add("policy", True, str(app.active_policy.to_dict()))
        finally:
            app.close()
    try:
        from .tools import sandbox_isolation
        mode = sandbox_isolation()
        add("sandbox", mode in ("namespace", "process"), mode)
    except Exception as exc:  # noqa: BLE001
        add("sandbox", False, f"probe failed: {exc}")
    ok = all(item["ok"] for item in checks)
    if args.json:
        payload: dict[str, Any] = {"ok": ok, "checks": checks}
        if fix_actions is not None:
            payload["fix"] = fix_actions
        _print_json(payload)
    else:
        if fix_actions is not None:
            if fix_actions:
                for action in fix_actions:
                    print(f"Fixed: {action}")
            else:
                print("Fix: nothing to repair")
        for item in checks:
            print(f"[{'ok' if item['ok'] else 'FAIL'}] {item['name']}: {item['detail']}")
        print(f"Doctor: {'ok' if ok else 'problems found'}")
    return 0 if ok else 1


def cmd_template(args: argparse.Namespace) -> int:
    app = AgentLab(args.home, offline_only=True)
    try:
        if args.template_command == "add":
            if args.file is not None:
                source = validate_io_path(args.file)
                try:
                    text = source.read_text(encoding="utf-8")
                except OSError as exc:
                    raise ValueError(f"cannot read template file: {exc}") from exc
            else:
                text = args.text or ""
            row = app.store.save_template(args.name, text)
            if args.json:
                _print_json(row)
            else:
                print(f"Stored template {row['name']}")
        elif args.template_command == "list":
            rows = app.store.list_templates()
            if args.json:
                _print_json(rows)
            else:
                for row in rows:
                    preview = " ".join(row["template"].split())[:100]
                    print(f"{row['name']}: {preview}")
        elif args.template_command == "show":
            row = app.store.get_template(args.name)
            if row is None:
                _error(f"Unknown template: {args.name}")
                return EXIT_ERROR
            if args.json:
                _print_json(row)
            else:
                sys.stdout.write(row["template"] + ("" if row["template"].endswith("\n") else "\n"))
        elif args.template_command == "delete":
            if not app.store.delete_template(args.name):
                _error(f"Unknown template: {args.name}")
                return EXIT_ERROR
            print(f"Deleted template {args.name}")
    finally:
        app.close()
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    app = AgentLab(args.home, offline_only=True)
    try:
        task = app.store.get_task(args.task_id)
        if task is None:
            _error(f"Unknown task: {args.task_id}")
            return EXIT_ERROR
        subtasks = app.store.list_subtasks(args.task_id)
        attempts = app.store.list_attempts(args.task_id)
        events = app.store.list_events(args.task_id, limit=10000)
        report = render_task_markdown(task, subtasks, attempts, events)
        destination = validate_io_path(args.path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        try:
            destination.write_text(report, encoding="utf-8")
        except OSError as exc:
            raise ValueError(f"cannot write export file: {exc}") from exc
        print(f"Exported task {args.task_id} to {destination}")
    finally:
        app.close()
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    app = AgentLab(args.home, offline_only=True)
    try:
        first = app.store.get_task(args.first_task)
        second = app.store.get_task(args.second_task)
        if first is None:
            _error(f"Unknown task: {args.first_task}")
            return EXIT_ERROR
        if second is None:
            _error(f"Unknown task: {args.second_task}")
            return EXIT_ERROR
        comparison = build_task_comparison(
            args.first_task, args.second_task, first, second,
            app.store.list_subtasks(args.first_task),
            app.store.list_subtasks(args.second_task))
        if args.json:
            _print_json(comparison)
        else:
            print(render_task_comparison(comparison))
    finally:
        app.close()
    return 0


def cmd_task(args: argparse.Namespace) -> int:
    app = AgentLab(args.home, offline_only=True)
    try:
        if args.task_command == "rename":
            task = app.store.rename_task(
                args.task_id, getattr(args, "new_id", None), goal=getattr(args, "goal", None))
            if task is None:
                _error(f"Unknown task: {args.task_id}")
                return EXIT_ERROR
            subtasks = app.store.list_subtasks(task["id"])
            if args.json:
                _print_json({"task": task, "subtasks": len(subtasks)})
            else:
                print(f"Renamed task {args.task_id} -> {task['id']}")
                print(f"Goal: {task['goal']}")
                print(f"Subtasks kept: {len(subtasks)}")
            return 0
        existing = app.store.get_task(args.task_id)
        if existing is None:
            _error(f"Unknown task: {args.task_id}")
            return EXIT_ERROR
        _confirm(args, f"Delete task {args.task_id} with subtasks, attempts and events?")
        counts = app.store.delete_task(args.task_id)
        if counts is None:
            _error(f"Unknown task: {args.task_id}")
            return EXIT_ERROR
        if args.json:
            _print_json(counts)
        else:
            print(f"Deleted task {args.task_id} "
                  f"({counts['subtasks']} subtasks, {counts['attempts']} attempts, "
                  f"{counts['events']} events)")
    finally:
        app.close()
    return 0


def cmd_config(args: argparse.Namespace) -> int:
    config = _load_cli_config(args)
    app = AgentLab(args.home, offline_only=False, env=_effective_env(config))
    try:
        profile = _selected_profile(args, app.store)
        budget = _effective_budget(args, config, profile)
        policy = _effective_policy(app, config, profile)
        backend = {
            key: redact_env_value(
                "AGENTLAB_" + key.upper(),
                "1" if value is True else ("0" if value is False else str(value)))
            for key, value in sorted((config.get("backend") or {}).items())
        }
        data = {
            "config_path": config["path"],
            "home": str(app.home),
            "profile": profile["name"] if profile else None,
            "budget": budget.to_dict(),
            "policy": policy.to_dict(),
            "active_policy": app.active_policy.to_dict(),
            "backend": backend,
            "router": app.router.describe(),
        }
        if args.json:
            _print_json(data)
        else:
            print(f"Config file: {data['config_path'] or '(none)'}")
            print(f"Home: {data['home']}")
            print(f"Profile: {data['profile'] or '(none)'}")
            print(f"Budget: {data['budget']}")
            print(f"Policy: {data['policy']}")
            print(f"Backend: {data['backend'] or '(none)'}")
            print("Router profiles:")
            for row in data["router"]:
                print(f"  - {row['name']}: quality={row['quality']} "
                      f"cost/1k={row['prompt_cost_per_1k']}/{row['completion_cost_per_1k']} "
                      f"general={row['general_purpose']} provider={row['provider']}")
    finally:
        app.close()
    return 0


def _collect_completion_data(parser: argparse.ArgumentParser
                             ) -> tuple[list[str], list[str], list[str]]:
    """Collect every parser command path, command word and option string."""
    commands: list[str] = []
    options: set[str] = set()

    def visit(current: argparse.ArgumentParser, path: list[str]) -> None:
        for action in current._actions:
            for opt in action.option_strings:
                options.add(opt)
            if isinstance(action, argparse._SubParsersAction):
                for name, child in action.choices.items():
                    child_path = path + [name]
                    commands.append(" ".join(child_path))
                    visit(child, child_path)

    visit(parser, [])
    words: set[str] = set()
    for path in commands:
        words.update(path.split())
    return sorted(dict.fromkeys(commands)), sorted(words), sorted(options)


def _completion_script(shell: str) -> str:
    commands, words, options = _collect_completion_data(build_parser())
    candidates = " ".join(sorted(set(words) | set(options)))
    heading = "\n".join(f"# command: {path}" for path in commands)
    if shell == "bash":
        return ("# static bash completion for agentlab\n"
                f"{heading}\n"
                "_agentlab_completion() {\n"
                "    local cur\n"
                "    cur=\"${COMP_WORDS[COMP_CWORD]}\"\n"
                f"    local candidates=\"{candidates}\"\n"
                "    COMPREPLY=( $(compgen -W \"${candidates}\" -- \"${cur}\") )\n"
                "}\n"
                "complete -F _agentlab_completion agentlab\n")
    quoted = " ".join(f"'{item}'" for item in sorted(set(words) | set(options)))
    return ("#compdef agentlab\n"
            f"{heading}\n"
            "_agentlab_completion() {\n"
            "    local -a candidates\n"
            f"    candidates=({quoted})\n"
            "    _describe 'agentlab command or option' candidates\n"
            "}\n"
            "compdef _agentlab_completion agentlab\n")


def cmd_completion(args: argparse.Namespace) -> int:
    sys.stdout.write(_completion_script(args.shell))
    return EXIT_SUCCESS


def cmd_watch(args: argparse.Namespace) -> int:
    store = Store((Path(args.home) if args.home else default_home()) / "agentlab.db")
    try:
        result = watch_goal_file(
            store, args.path, interval=args.interval, max_jobs=args.max_jobs,
            max_polls=args.max_polls, timeout=args.timeout, label=args.label)
    finally:
        store.close()
    if args.json:
        _print_json(result)
    else:
        print(f"Watch: {result['path']} polls={result['polls']} jobs={len(result['jobs'])}")
        for item in result["jobs"]:
            print(f"  queued job {item['job_id']} (poll {item['poll']}): {item['goal']}")
    return 0


class _CliArgumentParser(argparse.ArgumentParser):
    """Argument parser that reports usage errors with exit code 1 and a hint."""

    def error(self, message: str) -> None:
        self.print_usage(sys.stderr)
        _error(f"{self.prog}: error: {message}")
        raise SystemExit(EXIT_ERROR)


def build_parser() -> argparse.ArgumentParser:
    parser = _CliArgumentParser(
        prog="agentlab", description="AgentLab: reliable, resumable multi-agent orchestration",
        epilog="Exit codes: 0 success, 1 error, 2 paused, 3 budget pause, 4 lease lost.")
    parser.add_argument("--home", default=None, help="AgentLab data directory (default ~/.agentlab)")
    parser.add_argument("--profile", default=None,
                        help="named budget/policy profile in this home (default AGENTLAB_PROFILE)")
    parser.add_argument("--config", default=None,
                        help="path to agentlab.toml (default: ./agentlab.toml if present)")
    parser.add_argument("--version", action="version", version=f"agentlab {__version__}")
    parser.add_argument("--yes", action="store_true",
                        help="skip confirmation prompts for destructive commands")
    output_mode = parser.add_mutually_exclusive_group()
    output_mode.add_argument("--quiet", action="store_true",
                             help="suppress normal text output (JSON stays unchanged)")
    output_mode.add_argument("--verbose", dest="verbose_global", action="store_true",
                             help="add diagnostic detail to text output (JSON unchanged)")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("run", help="run a task")
    p.add_argument("goal", nargs="*")
    p.add_argument("--from-file", default=None,
                   help="read the goal from a file, or '-' for stdin")
    p.add_argument("--template", default=None,
                   help="render a stored prompt template as the goal")
    p.add_argument("--var", action="append", default=[],
                   help="template placeholder value KEY=VALUE (repeatable)")
    p.add_argument("--planner", choices=("auto", "structured", "llm"), default="auto")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--offline-only", action="store_true")
    p.add_argument("--dry-run", action="store_true",
                   help="show the deterministic plan and estimate without any model call")
    p.add_argument("--tag", action="append", default=None,
                   help="task tag for filtering with status --tag (repeatable)")
    p.add_argument("--dynamic-parallel", action="store_true",
                   help="shrink worker width on slow or failing batches, recover on success")
    p.add_argument("--json", action="store_true")
    _add_budget_args(p)
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("resume", help="resume a paused, interrupted or failed task")
    p.add_argument("task_id")
    p.add_argument("--planner", choices=("auto", "structured", "llm"), default="auto")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--offline-only", action="store_true")
    p.add_argument("--json", action="store_true")
    _add_budget_args(p)
    p.set_defaults(func=cmd_resume)

    p = sub.add_parser("status", help="show tasks or one task checkpoint")
    p.add_argument("task_id", nargs="?")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--status", choices=("pending", "running", "paused", "completed", "failed"),
                   default=None, help="filter task list by status")
    p.add_argument("--search", default=None, help="case-insensitive text search in goals")
    p.add_argument("--tag", default=None, help="filter tasks by exact (case-insensitive) tag")
    p.add_argument("--follow", action="store_true",
                   help="poll a task until it leaves pending/running (Ctrl+C stops cleanly)")
    p.add_argument("--poll-interval", type=float, default=0.5,
                   help="seconds between status --follow polls")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("plan", help="inspect a task plan as an ASCII DAG")
    psub = p.add_subparsers(dest="plan_command", required=True)
    q = psub.add_parser("show", help="show subtasks, statuses and dependencies")
    q.add_argument("task_id")
    q.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_plan)

    p = sub.add_parser("trace", help="show persisted event and attempt timeline")
    p.add_argument("task_id")
    p.add_argument("--limit", type=int, default=300)
    p.add_argument("--event-type", default=None, help="show only events of this type")
    p.add_argument("--subtask", default=None, help="show only events/attempts of this subtask")
    p.add_argument("--format", choices=("text", "jsonl"), default="text",
                   help="text timeline (default) or one JSON event per line (jsonl)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_trace)

    p = sub.add_parser("task", help="rename or delete task metadata (queue jobs stay)")
    tsub = p.add_subparsers(dest="task_command", required=True)
    q = tsub.add_parser("rename", help="change a task id and/or goal")
    q.add_argument("task_id")
    q.add_argument("new_id", nargs="?", default=None, help="new task id")
    q.add_argument("--goal", default=None, help="new goal text")
    q.add_argument("--json", action="store_true")
    q = tsub.add_parser("delete", help="delete a task with its subtasks/attempts/events")
    q.add_argument("task_id")
    q.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_task)

    p = sub.add_parser("config", help="show effective budgets, policy and router profiles")
    csub = p.add_subparsers(dest="config_command", required=True)
    q = csub.add_parser("show", help="show effective configuration from args, file and DB")
    _add_budget_args(q)
    q.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_config)

    p = sub.add_parser("usage", help="aggregate recorded attempts, tokens and costs")
    p.add_argument("--days", type=int, default=None, help="limit to the last N UTC days")
    p.add_argument("--cost-per-day", action="store_true",
                   help="show the daily cost history as an ASCII table")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_usage)

    p = sub.add_parser("knowledge", help="durable project knowledge")
    ksub = p.add_subparsers(dest="knowledge_command", required=True)
    k = ksub.add_parser("add")
    k.add_argument("kind")
    k.add_argument("key")
    k.add_argument("content")
    k.add_argument("--source", default="user")
    k.add_argument("--confidence", type=float, default=0.7)
    k.add_argument("--tag", action="append", default=None,
                   help="tag for filtering/export (repeatable)")
    k = ksub.add_parser("list")
    k.add_argument("--kind")
    k.add_argument("--tag", default=None, help="filter by tag")
    k.add_argument("--limit", type=int, default=50)
    k.add_argument("--min-confidence", type=float, default=0.0)
    k.add_argument("--json", action="store_true")
    k = ksub.add_parser("search")
    k.add_argument("query")
    k.add_argument("--limit", type=int, default=5)
    k.add_argument("--json", action="store_true")
    k = ksub.add_parser("export")
    k.add_argument("path")
    k = ksub.add_parser("import")
    k.add_argument("path")
    k = ksub.add_parser("delete")
    k.add_argument("kind")
    k.add_argument("key")
    k.add_argument("--reason", required=True, help="reason stored in the audit event")
    k = ksub.add_parser("conflicts")
    k.add_argument("--kind")
    k.add_argument("--limit", type=int, default=100)
    k.add_argument("--json", action="store_true")
    k = ksub.add_parser("audit")
    k.add_argument("--limit", type=int, default=100)
    k.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_knowledge)

    p = sub.add_parser("memory", help="inspect learned error patterns, reflections and statistics")
    msub = p.add_subparsers(dest="memory_command", required=True)
    for name in ("errors", "reflections", "lessons"):
        m = msub.add_parser(name)
        m.add_argument("kind", nargs="?")
        m.add_argument("--limit", type=int, default=20)
        m.add_argument("--json", action="store_true")
        if name == "lessons":
            m.add_argument("--sort", choices=("decayed", "raw"), default="decayed",
                           help="decayed usefulness (default) or raw without time decay")
            m.add_argument("--query", default="", help="lexically rank lessons matching this text")
    m = msub.add_parser("export")
    m.add_argument("path")
    m = msub.add_parser("import")
    m.add_argument("path")
    m = msub.add_parser("prompts")
    m.add_argument("--role")
    m.add_argument("--json", action="store_true")
    m = msub.add_parser("conflicts")
    m.add_argument("--kind")
    m.add_argument("--limit", type=int, default=100)
    m.add_argument("--json", action="store_true")
    m = msub.add_parser("forget")
    m.add_argument("kind")
    m.add_argument("key")
    m.add_argument("--reason", required=True, help="reason stored in the audit event")
    m = msub.add_parser("models")
    m.add_argument("--role", default=None, help="filter model stats by role")
    m.add_argument("--json", action="store_true")
    m = msub.add_parser("repairs")
    m.add_argument("--by-signature", action="store_true",
                   help="group repair counts and success rate by failure signature")
    m.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_memory)

    p = sub.add_parser("queue", help="durable job queue for long-running or unattended work")
    qsub = p.add_subparsers(dest="queue_command", required=True)
    q = qsub.add_parser("add")
    group = q.add_mutually_exclusive_group(required=True)
    group.add_argument("--goal")
    group.add_argument("--goal-file", help="read goal from file, or '-' for stdin")
    group.add_argument("--batch",
                       help="JSONL file with one {goal,label?} object per line, or '-' for stdin")
    group.add_argument("--resume-task")
    q.add_argument("--label", default=None, help="optional job label for grouping/filtering")
    q.add_argument("--priority", type=int, default=0,
                   help="integer priority; higher starts first, FIFO within a priority")
    q.add_argument("--at", default=None,
                   help="do not claim before this ISO-8601 UTC time or epoch seconds")
    q.add_argument("--json", action="store_true")
    q = qsub.add_parser("schedule", help="schedule a queued job for a later time")
    q.add_argument("job_id", type=int)
    q.add_argument("--at", required=True,
                   help="ISO-8601 UTC time or epoch seconds for the earliest claim")
    q.add_argument("--json", action="store_true")
    q = qsub.add_parser("list")
    q.add_argument("--limit", type=int, default=50)
    q.add_argument("--status", default=None,
                   help="filter by status (queued, running, paused, done, failed, cancelled)")
    q.add_argument("--kind", default=None, help="filter by kind (run, resume)")
    q.add_argument("--sort", choices=("id", "updated", "attempts", "priority"), default="id")
    q.add_argument("--has-error", action="store_true", help="show only jobs with an error text")
    q.add_argument("--label", default=None, help="filter by exact job label")
    q.add_argument("--verbose", action="store_true", help="show lease owner/expiry details")
    q.add_argument("--json", action="store_true")
    q = qsub.add_parser("export", help="export open jobs (queued/running/paused) as JSON")
    q.add_argument("path")
    q.add_argument("--json", action="store_true")
    q = qsub.add_parser("import", help="import open jobs from a queue export without duplicates")
    q.add_argument("path")
    q.add_argument("--json", action="store_true")
    q = qsub.add_parser("stats")
    q.add_argument("--by-day", action="store_true", help="print jobs grouped by creation day")
    q.add_argument("--json", action="store_true")
    q = qsub.add_parser("events", help="show the forensic event timeline for one job")
    q.add_argument("job_id", type=int)
    q.add_argument("--limit", type=int, default=500)
    q.add_argument("--json", action="store_true")
    q = qsub.add_parser("retry")
    q.add_argument("job_id", type=int, nargs="?")
    q.add_argument("--all-failed", action="store_true", help="requeue every failed job")
    q.add_argument("--dry-run", action="store_true", help="with --all-failed: only count")
    q = qsub.add_parser("cancel")
    q.add_argument("job_id", type=int, nargs="?")
    q.add_argument("--all-queued", action="store_true", help="cancel every queued job")
    q = qsub.add_parser("purge", help="delete old finished jobs (never tasks)")
    q.add_argument("--status", choices=("done", "failed", "cancelled", "paused"),
                   default="done")
    q.add_argument("--older-than-days", type=float, default=7.0)
    q.add_argument("--dry-run", action="store_true")
    q.add_argument("--json", action="store_true")
    q = qsub.add_parser("work")
    q.add_argument("--limit", type=int, default=20, help="maximum job executions")
    q.add_argument("--seed", type=int, default=0)
    q.add_argument("--lease-seconds", type=float, default=120.0,
                   help="lease duration before a crashed worker's job is reclaimed")
    q.add_argument("--idle-sleep", type=float, default=0.0,
                   help="seconds to wait when the queue is empty (0=exit immediately)")
    q.add_argument("--idle-timeout", type=float, default=60.0,
                   help="maximum total idle wait with --idle-sleep")
    q.add_argument("--until-done", action="store_true",
                   help="work until no claimable job remains (ignores --limit)")
    q.add_argument("--time-limit", type=float, default=0.0,
                   help="stop claiming new jobs after this many seconds (0=unlimited)")
    q.add_argument("--dead-letter-after", type=int, default=3,
                   help="move a job to failed/dead-letter after this many failures")
    q.add_argument("--webhook-url", default=None,
                   help="POST a job_finished JSON event here (default AGENTLAB_WEBHOOK_URL)")
    q.add_argument("--offline-only", action="store_true")
    _add_budget_args(q)
    p.set_defaults(func=cmd_queue)

    p = sub.add_parser("evolve", help="optimize policy in isolated subprocesses")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--split", default="dev")
    p.add_argument("--candidates", type=int, default=None)
    p.add_argument("--repeats", type=int, default=3,
                   help="repetitions per candidate on the dev split (paired mean latency gate)")
    p.add_argument("--timeout", type=float, default=240.0)
    p.add_argument("--out", default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_evolve)

    p = sub.add_parser("benchmark", help="run the reproducible benchmark suite")
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--seed", type=int, default=20261218)
    p.add_argument("--split", choices=("test", "dev", "all"), default="test")
    p.add_argument("--candidates", type=int, default=None)
    p.add_argument("--seeds", default=None,
                   help="comma-separated seeds for a multi-seed variance run (e.g. 1,2,3)")
    p.add_argument("--out", default="benchmarks/results/benchmark.json")
    p.add_argument("--md", default=None)
    p.add_argument("--skip-scalability", action="store_true")
    p.add_argument("--only", default=None,
                   help="comma-separated task ids to run instead of the whole split")
    p.add_argument("--task-timeout", type=float, default=None,
                   help="seconds per benchmark task before it is recorded as timeout")
    p.add_argument("--total-timeout", type=float, default=None,
                   help="seconds for the whole benchmark run before remaining tasks time out")
    p.add_argument("--jsonl", default=None,
                   help="write one JSON record per line to this path")
    p.add_argument("--compare", default=None,
                   help="compare against an earlier benchmark JSON; exit 1 on regression")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_benchmark)

    p = sub.add_parser("benchmark-online",
                       help="evaluate a real OpenAI-compatible LLM on corpus + free-text tasks")
    p.add_argument("--base-url", default=None,
                   help="OpenAI-compatible base URL (default: AGENTLAB_BASE_URL)")
    p.add_argument("--model", default=None, help="model id (default: AGENTLAB_MODEL)")
    p.add_argument("--repeats", type=int, default=1)
    p.add_argument("--seed", type=int, default=20261218)
    p.add_argument("--timeout", type=float, default=120.0, help="HTTP timeout per model call (s)")
    p.add_argument("--skip-freetext", action="store_true",
                   help="use only the 80 held-out corpus tasks")
    p.add_argument("--prompt-cost-per-1k", type=float, default=0.0)
    p.add_argument("--completion-cost-per-1k", type=float, default=0.0)
    p.add_argument("--model-file", default="", help="model filename for the report")
    p.add_argument("--model-sha256", default="", help="model checksum for the report")
    p.add_argument("--runtime", default="llama.cpp OpenAI-compatible server")
    p.add_argument("--out", default="benchmarks/results/benchmark_online.json")
    p.add_argument("--md", default="BENCHMARKS_ONLINE.md")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_benchmark_online)

    p = sub.add_parser("stress", help="scalability test across parts and parallel widths")
    p.add_argument("--parts", default="2,4,8,16,32")
    p.add_argument("--parallel", default="1,4,8")
    p.add_argument("--repeats", type=int, default=2)
    p.add_argument("--seed", type=int, default=20261218)
    p.add_argument("--out", default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_stress)

    p = sub.add_parser("policy", help="show or reset the active policy")
    psub = p.add_subparsers(dest="policy_command", required=True)
    for name in ("show", "reset"):
        q = psub.add_parser(name)
        q.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_policy)

    p = sub.add_parser("init", help="initialize the AgentLab home directory safely")
    p.add_argument("--force", action="store_true",
                   help="reinitialize an existing home after confirmation")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("backup", help="write a consistent SQLite backup copy")
    p.add_argument("path")
    p.set_defaults(func=cmd_backup)

    p = sub.add_parser("db", help="compact or export the SQLite database")
    dsub = p.add_subparsers(dest="db_command", required=True)
    q = dsub.add_parser("vacuum", help="compact the SQLite database after confirmation")
    q.add_argument("--json", action="store_true")
    q = dsub.add_parser("retain", help="prune old attempts/events/job events/knowledge by age")
    q.add_argument("--attempts-days", type=float, default=0.0)
    q.add_argument("--events-days", type=float, default=0.0)
    q.add_argument("--job-events-days", type=float, default=0.0)
    q.add_argument("--knowledge-days", type=float, default=0.0)
    q.add_argument("--dry-run", action="store_true")
    q.add_argument("--vacuum", action="store_true", help="VACUUM after pruning")
    q.add_argument("--json", action="store_true")
    q = dsub.add_parser("export", help="export tasks and jobs as a JSON snapshot")
    q.add_argument("path")
    q = dsub.add_parser("import", help="import tasks and jobs from a JSON snapshot")
    q.add_argument("path")
    p.set_defaults(func=cmd_db)

    p = sub.add_parser("verify", help="run one deterministic verifier check")
    p.add_argument("example", nargs="?", default=None,
                   help="example goal to check (prompts for the answer interactively)")
    p.add_argument("--goal", default=None, help="structured goal parsed as exactly one subtask")
    p.add_argument("--kind", default=None, help="explicit verifier kind (skips planning)")
    p.add_argument("--inputs", default=None, help="JSON object with parsed inputs for --kind")
    p.add_argument("--answer", default=None, help="candidate answer to verify")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("models", help="model profiles and health checks")
    msub = p.add_subparsers(dest="models_command", required=True)
    q = msub.add_parser("check", help="short probe per model profile with latency")
    q.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_models)

    p = sub.add_parser("doctor", help="check Python, home, database, backend and sandbox")
    p.add_argument("--fix", action="store_true",
                   help="repair missing home, old job columns and WAL files")
    p.add_argument("--env", action="store_true",
                   help="list set AGENTLAB_* variables with secrets masked")
    p.add_argument("--sandbox-probe", action="store_true",
                   help="probe the sandbox and report its active mode and reason")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_doctor)

    p = sub.add_parser("version", help="show AgentLab, Python and SQLite versions")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_version)

    p = sub.add_parser("template", aliases=["templates"],
                       help="store and render reusable prompt templates")
    tsub = p.add_subparsers(dest="template_command", required=True)
    q = tsub.add_parser("add", help="store or replace a prompt template")
    q.add_argument("name")
    group = q.add_mutually_exclusive_group(required=True)
    group.add_argument("--text", help="template text with {placeholder} fields")
    group.add_argument("--file", help="read template text from a file")
    q.add_argument("--json", action="store_true")
    q = tsub.add_parser("list", help="list stored templates")
    q.add_argument("--json", action="store_true")
    q = tsub.add_parser("show", help="print one template")
    q.add_argument("name")
    q.add_argument("--json", action="store_true")
    q = tsub.add_parser("delete", help="delete a stored template")
    q.add_argument("name")
    p.set_defaults(func=cmd_template)

    p = sub.add_parser("export", help="export one task as a Markdown report")
    p.add_argument("task_id")
    p.add_argument("path")
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("compare", help="compare two tasks: answer, tokens and verification")
    p.add_argument("first_task")
    p.add_argument("second_task")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_compare)

    p = sub.add_parser("watch", help="watch a goal file and enqueue a job when it changes")
    p.add_argument("path")
    p.add_argument("--interval", type=float, default=1.0)
    p.add_argument("--max-jobs", type=int, default=0,
                   help="stop after this many new jobs (0=unlimited)")
    p.add_argument("--max-polls", type=int, default=0,
                   help="stop after this many polls (0=unlimited)")
    p.add_argument("--timeout", type=float, default=0.0,
                   help="stop after this many seconds (0=unlimited)")
    p.add_argument("--label", default="watch")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_watch)

    p = sub.add_parser("profile", help="manage named budget/policy profiles in this home")
    psub = p.add_subparsers(dest="profile_command", required=True)
    q = psub.add_parser("set", help="store or update a profile")
    q.add_argument("name")
    _add_budget_args(q)
    q.add_argument("--policy-json", default=None, help="policy as a JSON object")
    q.add_argument("--json", action="store_true")
    q = psub.add_parser("list", help="list stored profiles")
    q.add_argument("--json", action="store_true")
    q = psub.add_parser("show", help="show one stored profile")
    q.add_argument("name")
    q.add_argument("--json", action="store_true")
    q = psub.add_parser("delete", help="delete a stored profile")
    q.add_argument("name")
    p.set_defaults(func=cmd_profile)

    p = sub.add_parser("archive", help="export and import tasks as JSONL archives")
    asub = p.add_subparsers(dest="archive_command", required=True)
    q = asub.add_parser("export", help="write tasks as JSONL with IDs")
    q.add_argument("path")
    q.add_argument("--older-than-days", type=float, default=0.0,
                   help="only tasks older than this many days (0=all)")
    q.add_argument("--status", choices=("pending", "running", "paused", "completed", "failed"),
                   default=None)
    q.add_argument("--json", action="store_true")
    q = asub.add_parser("move", help="move old completed tasks to JSONL and compact the DB")
    q.add_argument("path")
    q.add_argument("--older-than-days", type=float, default=0.0,
                   help="only completed tasks older than this many days (0=all)")
    q.add_argument("--dry-run", action="store_true")
    q.add_argument("--no-vacuum", action="store_true", help="skip VACUUM after deleting")
    q.add_argument("--json", action="store_true")
    q = asub.add_parser("import", help="restore tasks from a JSONL archive")
    q.add_argument("path")
    q.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_archive)

    p = sub.add_parser("quickstart", help="set up the home and show a first offline run")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_quickstart)

    p = sub.add_parser("completion", help="print a static bash or zsh completion script")
    p.add_argument("shell", choices=("bash", "zsh"))
    p.set_defaults(func=cmd_completion)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        if exc.code in (0, None):
            raise
        return EXIT_ERROR
    quiet = bool(getattr(args, "quiet", False))
    verbose = bool(getattr(args, "verbose_global", False)) and not quiet
    json_output = _is_json_output(args)
    try:
        if json_output:
            return int(args.func(args))
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            code = int(args.func(args))
        if quiet:
            return code
        text = buffer.getvalue()
        if verbose:
            text += f"[verbose] command: {args.command} exit={code}\n"
        sys.stdout.write(_format_text_output(text))
        return code
    except BudgetPaused as exc:
        message = redact_text(str(exc))
        print(f"Error: {message}", file=sys.stderr)
        print("Next: agentlab resume <task_id> --max-tokens 40000 "
              "(or raise the matching --max-* limit)", file=sys.stderr)
        return EXIT_BUDGET
    except (AgentLabError, ValueError) as exc:
        message = redact_text(str(exc))
        print(f"Error: {message}", file=sys.stderr)
        print(f"Next: {_next_step_hint(str(message))}", file=sys.stderr)
        return EXIT_ERROR
    except KeyboardInterrupt:
        print("Interrupted. Next: agentlab status (then 'agentlab resume <task_id>' "
              "for paused tasks).", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
