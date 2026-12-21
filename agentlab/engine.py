"""Durable DAG orchestrator: parallel execution, pause/resume and final integration."""
from __future__ import annotations

import hashlib
import json
import random
import secrets
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable

from .agents import AgentFactory, Worker, seed_for
from .budget import RunGuard
from .memory import Memory, error_signature
from .models import estimate_tokens
from .planner import (
    build_planner_request_parts, parse_plan_response, plan_hash, plan_structured, repair_plan,
    validate_plan,
)
from .prompts import PromptRegistry
from .router import ModelRouter
from .store import Store, utcnow
from .types import (
    Budget, BudgetPaused, ModelError, ModelRequest, Plan, PlanValidationError, Policy, Subtask,
    SubtaskResult, TaskStatus, Usage,
)


class ParallelismController:
    """Adaptive worker width: shrink on failures or slow batches, recover on success."""

    def __init__(self, max_width: int, slow_ms: float = 500.0):
        if int(max_width) < 1:
            raise ValueError("max_width must be >= 1")
        if float(slow_ms) <= 0:
            raise ValueError("slow_ms must be > 0")
        self.max_width = int(max_width)
        self.width = int(max_width)
        self.slow_ms = float(slow_ms)

    def observe(self, *, dispatched: int, failed: int,
                latencies_ms: list[float]) -> dict[str, Any]:
        previous = self.width
        max_latency = max(latencies_ms) if latencies_ms else 0.0
        if failed > 0:
            self.width = max(1, self.width // 2)
            reason = "failure"
        elif self.width > 1 and max_latency > self.slow_ms:
            self.width = max(1, self.width - 1)
            reason = "slow"
        elif self.width < self.max_width:
            self.width = min(self.max_width, self.width + 1)
            reason = "recover"
        else:
            reason = "stable"
        return {
            "previous": previous, "width": self.width, "reason": reason,
            "dispatched": int(dispatched), "failed": int(failed),
            "max_latency_ms": round(float(max_latency), 3),
            "slow_threshold_ms": self.slow_ms,
        }


def result_cache_key(subtask: Subtask, dep_results: dict[str, dict[str, Any]]) -> str:
    """Stable hash over a subtask definition and its resolved dependency answers."""
    payload = {
        "kind": subtask.kind,
        "instruction": subtask.instruction,
        "inputs": subtask.inputs,
        "verifier": subtask.verifier,
        "depends": [
            {"id": dep, "answer": str((dep_results.get(dep) or {}).get("answer", ""))}
            for dep in subtask.depends_on
        ],
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def estimate_plan(plan: Plan, budget: Budget, *, planner_requested: str = "auto",
                  policy: Policy | None = None, prompt_cost_per_1k: float = 0.0,
                  completion_cost_per_1k: float = 0.0,
                  cost_model: str = "offline-v1") -> dict[str, Any]:
    """Deterministic dry-run estimate: plan, call counts, tokens and cost, no model call."""
    run_policy = policy or Policy()
    workers = [sub for sub in plan.subtasks if sub.kind != "synthesize"]
    first_calls = 0
    max_calls = 0
    first_prompt_tokens = 0
    worst_prompt_tokens = 0
    worst_completion_tokens = 0
    subtask_estimates: list[dict[str, Any]] = []
    for sub in workers:
        candidates = max(1, int(run_policy.explore.get(sub.kind, 1)))
        prompt_estimate = estimate_tokens(
            sub.instruction + " " + json.dumps(sub.inputs, sort_keys=True)) + 64
        completion_max = 1024 if sub.kind == "general" else 512
        calls = candidates + max(0, budget.max_attempts - 1)
        first_calls += candidates
        max_calls += calls
        first_prompt_tokens += prompt_estimate * candidates
        worst_prompt_tokens += prompt_estimate * calls
        worst_completion_tokens += completion_max * calls
        worst_prompt_cost = prompt_estimate * calls * float(prompt_cost_per_1k) / 1000.0
        worst_completion_cost = completion_max * calls * float(completion_cost_per_1k) / 1000.0
        subtask_estimates.append({
            "id": sub.id,
            "kind": sub.kind,
            "candidates": candidates,
            "max_calls": calls,
            "prompt_tokens": prompt_estimate,
            "max_completion_tokens": completion_max,
            "estimated_first_round_tokens": prompt_estimate * candidates,
            "estimated_worst_tokens": prompt_estimate * calls + completion_max * calls,
            "estimated_worst_cost_usd": round(worst_prompt_cost + worst_completion_cost, 8),
        })
    worst_case_tokens = worst_prompt_tokens + worst_completion_tokens
    first_round_cost = first_prompt_tokens * float(prompt_cost_per_1k) / 1000.0
    worst_case_cost = (
        worst_prompt_tokens * float(prompt_cost_per_1k) / 1000.0
        + worst_completion_tokens * float(completion_cost_per_1k) / 1000.0
    )
    max_cost = float(budget.max_cost_usd)
    fits_cost = True if max_cost <= 0 else worst_case_cost <= max_cost + 1e-12
    return {
        "dry_run": True,
        "goal": plan.goal,
        "planner": plan.planner,
        "planner_requested": planner_requested,
        "plan": plan.to_dict(),
        "plan_hash": plan_hash(plan),
        "subtasks": len(plan.subtasks),
        "workers": len(workers),
        "model_calls": 0,
        "estimated_first_round_calls": first_calls,
        "max_model_calls": max_calls,
        "estimated_prompt_tokens": first_prompt_tokens,
        "max_completion_tokens": worst_completion_tokens,
        "worst_case_tokens": worst_case_tokens,
        "max_attempts": budget.max_attempts,
        "budget_max_tokens": budget.max_tokens,
        "fits_token_budget": worst_case_tokens <= budget.max_tokens,
        "cost_model": cost_model,
        "estimated_first_round_cost_usd": round(first_round_cost, 8),
        "worst_case_cost_usd": round(worst_case_cost, 8),
        "budget_max_cost_usd": max_cost,
        "fits_cost_budget": fits_cost,
        "subtask_estimates": subtask_estimates,
        "over_budget_subtasks": [
            item["id"] for item in subtask_estimates
            if (budget.max_tokens > 0 and item["estimated_worst_tokens"] > budget.max_tokens)
            or (max_cost > 0 and item["estimated_worst_cost_usd"] > max_cost)
        ],
        "note": "no model call is made during dry-run; the deterministic planner is used",
    }


class Engine:
    """Deterministic outer loop around stochastic or deterministic model workers."""

    def __init__(self, router: ModelRouter, store: Store, memory: Memory,
                 prompts: PromptRegistry, policy: Policy, seed: int = 0,
                 planner: str = "auto", max_plan_subtasks: int = 12,
                 dynamic_parallel: bool = False, slow_batch_ms: float = 500.0):
        if planner not in ("auto", "structured", "llm"):
            raise ValueError("planner must be auto, structured or llm")
        self.router = router
        self.store = store
        self.memory = memory
        self.prompts = prompts
        self.policy = policy.validate()
        self.seed = int(seed)
        self.planner = planner
        self.max_plan_subtasks = max_plan_subtasks
        self.dynamic_parallel = bool(dynamic_parallel)
        self.slow_batch_ms = float(slow_batch_ms)
        if self.slow_batch_ms <= 0:
            raise ValueError("slow_batch_ms must be > 0")
        self.factory = AgentFactory()
        self._cancel_check: Callable[[], bool] | None = None

    # ------------------------------------------------------------------ API
    def run(self, goal: str, budget: Budget | None = None,
            policy: Policy | None = None, task_id: str | None = None,
            cancel_check: Callable[[], bool] | None = None,
            tags: Any = None) -> dict[str, Any]:
        goal = (goal or "").strip()
        if not goal:
            raise ValueError("goal must not be empty")
        if len(goal) > 50000:
            raise ValueError("goal is too long (maximum 50000 characters)")
        budget = budget or Budget()
        run_policy = (policy or self.policy).validate()
        self.prompts.set_strategy(run_policy.prompt_strategy)
        task_id = task_id or self._new_task_id()
        if self.store.get_task(task_id) is not None:
            raise ValueError(f"task id already exists: {task_id}")
        plan, plan_usage, planner_pause = self._make_plan(task_id, goal, budget)
        config = {
            "budget": budget.to_dict(), "policy": run_policy.to_dict(),
            "seed": self.seed, "planner": self.planner,
            "planner_pending": bool(planner_pause),
            "dynamic_parallel": self.dynamic_parallel,
            "slow_batch_ms": self.slow_batch_ms,
        }
        self.store.create_task(task_id, goal, plan, config, plan_usage, tags=tags)
        self.store.add_event(task_id, "plan_created", {
            "planner": plan.planner, "root_id": plan.root_id,
            "subtasks": [{"id": s.id, "kind": s.kind, "depends_on": s.depends_on,
                          "part_label": s.part_label} for s in plan.subtasks],
            "plan_tokens": plan_usage.total_tokens,
        })
        if planner_pause:
            self.store.update_task(task_id, status=TaskStatus.PAUSED.value,
                                   error=f"paused: {planner_pause}"[:1500])
            self.store.add_event(task_id, "task_paused", {
                "reason": planner_pause, "usage": plan_usage.to_dict(),
            })
            return self.store.get_task(task_id) or {}
        self._cancel_check = cancel_check
        try:
            return self._drive(task_id)
        finally:
            self._cancel_check = None

    def dry_run(self, goal: str, budget: Budget | None = None) -> dict[str, Any]:
        """Plan and estimate a goal without making any model call or storing a task."""
        goal = (goal or "").strip()
        if not goal:
            raise ValueError("goal must not be empty")
        if len(goal) > 50000:
            raise ValueError("goal is too long (maximum 50000 characters)")
        run_budget = budget or Budget()
        plan = plan_structured(goal)
        entries = self.router.entries
        cost_entry = None
        if entries:
            cost_entry = max(
                entries,
                key=lambda entry: (entry.profile.prompt_cost_per_1k
                                   + entry.profile.completion_cost_per_1k,
                                   entry.profile.name))
        prompt_cost = cost_entry.profile.prompt_cost_per_1k if cost_entry else 0.0
        completion_cost = cost_entry.profile.completion_cost_per_1k if cost_entry else 0.0
        cost_model = cost_entry.profile.name if cost_entry else "none"
        return estimate_plan(
            plan, run_budget, planner_requested=self.planner, policy=self.policy,
            prompt_cost_per_1k=prompt_cost, completion_cost_per_1k=completion_cost,
            cost_model=cost_model)

    def resume(self, task_id: str, cancel_check: Callable[[], bool] | None = None,
               **overrides: Any) -> dict[str, Any]:
        task = self.store.get_task(task_id)
        if task is None:
            raise ValueError(f"unknown task: {task_id}")
        config = task["config"]
        expected_hash = config.get("plan_hash")
        actual_hash = plan_hash(task["plan"])
        if not isinstance(expected_hash, str) or not expected_hash:
            raise ValueError(f"checkpoint for {task_id} has no plan hash")
        if actual_hash != expected_hash:
            raise ValueError(
                f"plan hash mismatch for {task_id}: checkpoint plan was modified")
        if task["status"] == TaskStatus.COMPLETED.value:
            return task
        budget = Budget.from_dict(config.get("budget"))
        for key in ("max_tokens", "max_cost_usd", "max_daily_cost_usd", "max_seconds",
                    "max_agents", "max_parallel", "max_attempts", "max_steps", "max_replans"):
            if overrides.get(key) is not None:
                setattr(budget, key, overrides[key])
        budget = Budget(**budget.to_dict())
        config["budget"] = budget.to_dict()
        if config.get("planner_pending"):
            plan, plan_usage, planner_pause = self._make_plan(task_id, task["goal"], budget)
            if planner_pause:
                self.store.update_task(
                    task_id, config_json=json.dumps(config), status=TaskStatus.PAUSED.value,
                    error=f"paused: {planner_pause}"[:1500],
                )
                self.store.add_event(task_id, "task_paused", {
                    "reason": planner_pause, "usage": task.get("usage", {}),
                })
                return self.store.get_task(task_id) or {}
            config["planner_pending"] = False
            config["plan_hash"] = plan_hash(plan)
            self.store.sync_plan(task_id, plan)
            self.store.add_event(task_id, "plan_replaced", {
                "planner": plan.planner, "subtasks": len(plan.subtasks),
                "plan_tokens": plan_usage.total_tokens,
            })
        self.store.update_task(task_id, config_json=json.dumps(config), error=None)
        self.store.reset_subtasks(task_id, ("running", "failed"), "pending")
        self.store.add_event(task_id, "task_resumed", {
            "budget": budget.to_dict(), "previous_status": task["status"],
        })
        self._cancel_check = cancel_check
        try:
            return self._drive(task_id)
        finally:
            self._cancel_check = None

    @staticmethod
    def _new_task_id() -> str:
        stamp = utcnow().replace("-", "").replace(":", "").replace("+0000", "Z")
        stamp = stamp.replace("T", "-").split(".")[0].replace("Z", "")
        return f"task_{stamp}_{secrets.token_hex(3)}"

    # -------------------------------------------------------------- planning
    def _make_plan(self, task_id: str, goal: str,
                   budget: Budget) -> tuple[Plan, Usage, str | None]:
        structured = plan_structured(goal)
        want_llm = self.planner == "llm" or (
            self.planner == "auto" and structured.planner == "single"
            and self.router.has_general_backend()
        )
        if not want_llm:
            return structured, Usage(), None
        if not self.router.has_general_backend():
            self.store.add_event(task_id, "planner_fallback", {
                "reason": "no general-purpose model backend is configured",
            })
            return structured, Usage(), None
        planner_seed = seed_for(self.seed, task_id, "planner")
        planner_origin = f"task_seed={self.seed};task_id={task_id};role=planner"
        rng = random.Random(planner_seed)
        variant = self.prompts.choose("Planner", rng)
        system, user = build_planner_request_parts(goal, self.max_plan_subtasks)
        request = ModelRequest(
            role="Planner", kind="plan", instruction="Create a validated task plan.",
            system_prompt=system, user_prompt=user, goal=goal, inputs={"goal": goal},
            prompt_variant=variant, seed=planner_seed,
            temperature=0.0, max_output_tokens=1400, requires_general=True,
        )
        plan_usage = Usage()
        # Reserve estimated prompt tokens, maximum completion and worst-case cost before the
        # planner call, exactly like worker calls. A budget that cannot cover the planner
        # pauses the task before any model call instead of overshooting.
        planner_guard = RunGuard(Usage(), budget, daily_cost_usd=self.store.daily_cost_usd())
        prompt_estimate = estimate_tokens(system + "\n" + user)
        try:
            reserve_cost = self.router.cost_upper_bound(
                request, budget.max_cost_usd, prompt_estimate, request.max_output_tokens)
        except BudgetPaused as exc:
            return structured, plan_usage, str(exc)
        except ModelError:
            reserve_cost = 0.0
        try:
            reservation = planner_guard.reserve_model_call(
                prompt_estimate, request.max_output_tokens, reserve_cost)
        except BudgetPaused as exc:
            return structured, plan_usage, str(exc)
        try:
            response = self.router.complete(request, remaining_cost_usd=budget.max_cost_usd)
        except BudgetPaused as exc:
            planner_guard.release_model_call(reservation)
            return structured, plan_usage, str(exc)
        except ModelError as exc:
            planner_guard.release_model_call(reservation)
            self.store.add_event(task_id, "planner_failed", {"error": str(exc)[:400]})
            self.prompts.update("Planner", variant, False, 0.0)
            return structured, plan_usage, None
        except BaseException:
            planner_guard.release_model_call(reservation)
            raise
        planner_guard.settle_model_call(
            reservation, prompt_tokens=response.prompt_tokens,
            completion_tokens=response.completion_tokens, cost_usd=response.cost_usd,
            latency_ms=response.latency_ms,
        )
        plan_usage = planner_guard.snapshot()
        plan_usage.tool_calls = 1
        parsed_ok = True
        error: str | None = None
        try:
            plan = parse_plan_response(response.text, goal, self.max_plan_subtasks, planner="llm")
        except PlanValidationError as exc:
            parsed_ok = False
            error = str(exc)
            plan = structured
            # I-71: one targeted repair request carrying the validation error.
            repair_prompt = (
                user + "\n\nYour previous answer failed validation: " + str(exc) +
                "\nPrevious answer:\n" + (response.text or "") +
                "\nReturn only a corrected JSON plan."
            )
            repair_request = ModelRequest(
                role="Planner", kind="plan", instruction="Repair the invalid JSON plan.",
                system_prompt=system, user_prompt=repair_prompt, goal=goal,
                inputs={"goal": goal}, prompt_variant=variant, seed=planner_seed,
                temperature=0.0, max_output_tokens=1400, requires_general=True,
            )
            repair_estimate = estimate_tokens(system + "\n" + repair_prompt)
            reservation = None
            try:
                reservation = planner_guard.reserve_model_call(
                    repair_estimate, repair_request.max_output_tokens, 0.0)
            except BudgetPaused:
                reservation = None
            if reservation is not None:
                try:
                    repair_response = self.router.complete(
                        repair_request, remaining_cost_usd=budget.max_cost_usd)
                except (BudgetPaused, ModelError):
                    repair_response = None
                if repair_response is not None:
                    planner_guard.settle_model_call(
                        reservation,
                        prompt_tokens=repair_response.prompt_tokens,
                        completion_tokens=repair_response.completion_tokens,
                        cost_usd=repair_response.cost_usd,
                        latency_ms=repair_response.latency_ms,
                    )
                    plan_usage = planner_guard.snapshot()
                    try:
                        plan = parse_plan_response(
                            repair_response.text, goal, self.max_plan_subtasks, planner="llm")
                        parsed_ok = True
                        error = None
                        response = repair_response
                    except PlanValidationError as exc2:
                        error = str(exc2)
                        plan = structured
                        parsed_ok = False
                else:
                    planner_guard.release_model_call(reservation)
        self.store.add_attempt(
            task_id=task_id, subtask_id="planner", role="Planner", model=response.model,
            prompt_variant=variant, attempt_no=1, prompt_tokens=response.prompt_tokens,
            completion_tokens=response.completion_tokens, cost_usd=response.cost_usd,
            latency_ms=response.latency_ms, verified=parsed_ok, reward=1.0 if parsed_ok else 0.0,
            error=error, output_text=response.text,
            prompt_chars=len(system) + 1 + len(user),
            completion_chars=len(response.text or ""),
            estimator_version=response.estimator_version,
            seed=int(planner_seed), seed_origin=planner_origin,
        )
        self.prompts.update("Planner", variant, parsed_ok, 1.0 if parsed_ok else 0.0)
        self.store.record_model_trial(response.model, "Planner", parsed_ok,
                                      response.cost_usd, response.latency_ms)
        self.store.add_event(task_id, "planner_result", {
            "ok": parsed_ok, "error": error, "planner_used": plan.planner,
        })
        return plan, plan_usage, None

    # ----------------------------------------------------------- orchestration
    def _drive(self, task_id: str, max_steps_override: int | None = None) -> dict[str, Any]:
        task = self.store.get_task(task_id)
        if task is None:
            raise ValueError(f"unknown task: {task_id}")
        if task["status"] == TaskStatus.COMPLETED.value:
            return task
        config = task["config"]
        plan = Plan.from_dict(task["plan"])
        validate_plan(plan)
        budget = Budget.from_dict(config.get("budget"))
        policy = Policy.from_dict(config.get("policy"))
        seed = int(config.get("seed", self.seed))
        self.prompts.set_strategy(policy.prompt_strategy)
        old_usage = Usage.from_dict(task.get("usage"))
        usage = self.store.merge_attempt_usage(task_id, old_usage)
        deadline = time.monotonic() + budget.max_seconds if budget.max_seconds > 0 else None
        guard = RunGuard(usage, budget, deadline=deadline,
                         daily_cost_usd=self.store.daily_cost_usd(),
                         warned=self.store.has_event(task_id, "budget_warning"))
        self.store.update_task(task_id, status=TaskStatus.RUNNING.value, error=None)
        self.store.save_task_usage(task_id, guard.snapshot())
        self.store.add_event(task_id, "run_started", {"usage": guard.snapshot().to_dict()})
        max_steps = budget.max_steps if max_steps_override is None else max_steps_override
        steps_done = 0
        controller = None
        if bool(config.get("dynamic_parallel", self.dynamic_parallel)):
            controller = ParallelismController(
                budget.max_parallel,
                slow_ms=float(config.get("slow_batch_ms", self.slow_batch_ms)))
        replans_used = sum(1 for event in self.store.list_events(task_id, limit=100000)
                           if event["type"] == "plan_repaired")
        while True:
            rows = self.store.list_subtasks(task_id)
            states = {row["subtask_id"]: row for row in rows}
            if states[plan.root_id]["status"] == "done":
                return self._finalize(task_id, plan, states, guard)
            if self._cancel_check is not None and self._cancel_check():
                return self._pause(task_id, "cancelled by user", guard)
            failed = [row for row in rows if row["status"] == "failed"]
            if failed:
                first = failed[0]
                detail = (first["error"] or (first.get("result") or {}).get("detail")
                          or "verification failed")
                if replans_used < budget.max_replans:
                    tried = {
                        event["data"].get("strategy") for event in
                        self.store.list_events(task_id, limit=100000)
                        if event["type"] == "plan_repaired"
                        and event["data"].get("subtask_id") == first["subtask_id"]
                    }
                    failed_kind = next(
                        (s.kind for s in plan.subtasks if s.id == first["subtask_id"]),
                        "general")
                    repair = repair_plan(plan, first["subtask_id"], tried,
                                         allow_general=self.router.has_general_backend())
                    if repair is not None:
                        plan, info = repair
                        replans_used += 1
                        failed_result = first.get("result") or {}
                        failure_signature = str(failed_result.get("signature") or "")
                        if not failure_signature:
                            failure_signature = error_signature(
                                failed_kind, str(failed_result.get("error_type") or "verification"),
                                detail)
                        self.store.sync_plan(task_id, plan, reset_ids=[first["subtask_id"]])
                        self.store.add_event(task_id, "plan_repaired", {
                            "round": replans_used, "subtask_id": first["subtask_id"],
                            "strategy": info.get("strategy"), "detail": info.get("detail"),
                            "old_kind": info.get("old_kind"), "new_kind": info.get("new_kind"),
                            "new_subtasks": info.get("new_subtasks", []),
                            "signature": failure_signature,
                            "error_type": str(failed_result.get("error_type") or "verification"),
                        })
                        continue
                return self._fail(task_id, first["subtask_id"], detail, guard)
            if max_steps and steps_done >= max_steps:
                return self._pause(task_id, f"step slice reached ({max_steps} subtasks); resume to continue",
                                   guard)
            if deadline is not None and time.monotonic() >= deadline:
                return self._pause(task_id, f"time slice reached ({budget.max_seconds:g}s); resume to continue",
                                   guard)
            pending = [row for row in rows if row["status"] == "pending"]
            ready = [
                row for row in pending
                if all(states[dep]["status"] == "done" for dep in row["spec"].get("depends_on", []))
            ]
            ready.sort(key=lambda row: (int(row["ordinal"]), row["subtask_id"]))
            if not ready:
                return self._fail(task_id, "plan", "no runnable subtasks; dependency deadlock or missing results",
                                  guard)
            remaining_steps = (max_steps - steps_done) if max_steps else len(ready)
            agent_slots = guard.available_agent_slots()
            if agent_slots <= 0:
                return self._pause(task_id, f"agent budget reached ({budget.max_agents}); resume with a larger --max-agents",
                                   guard)
            width_limit = controller.width if controller is not None else budget.max_parallel
            batch = ready[:min(len(ready), remaining_steps, agent_slots, width_limit)]
            guard.add_agents(len(batch))
            self._emit_budget_warning(task_id, guard)
            self.store.save_task_usage(task_id, guard.snapshot())
            completed_results = {
                sid: row["result"] for sid, row in states.items()
                if row["status"] == "done" and row["result"] is not None
            }
            paused_reason = ""
            failed_sid = ""
            batch_failures = 0
            batch_latencies: list[float] = []
            with ThreadPoolExecutor(max_workers=min(width_limit, len(batch))) as pool:
                future_map = {
                    pool.submit(self._run_subtask, task_id, task["goal"], plan, row["spec"],
                                completed_results, guard, policy, seed): row
                    for row in batch
                }
                for future in as_completed(future_map):
                    row = future_map[future]
                    sid = row["subtask_id"]
                    try:
                        result: SubtaskResult = future.result()
                    except BudgetPaused as exc:
                        paused_reason = paused_reason or str(exc)
                        continue
                    except Exception as exc:  # isolate a worker crash as a failed subtask
                        result = SubtaskResult(
                            subtask_id=sid, answer="", verified=False,
                            detail=f"unexpected worker error: {type(exc).__name__}: {exc}",
                            error_type="internal",
                        )
                    payload = result.to_dict()
                    steps_done += 1
                    batch_latencies.append(float(result.latency_ms))
                    if result.verified:
                        self.store.update_subtask(task_id, sid, "done", result=payload)
                        self.store.add_event(task_id, "subtask_completed", {
                            "subtask_id": sid, "agent": result.agent, "model": result.model,
                            "prompt_variant": result.prompt_variant, "attempts": result.attempts,
                            "detail": result.detail,
                        })
                    else:
                        batch_failures += 1
                        failed_sid = failed_sid or sid
                        self.store.update_subtask(task_id, sid, "failed", result=payload,
                                                  error=result.detail[:1000])
                        self.store.add_event(task_id, "subtask_failed", {
                            "subtask_id": sid, "attempts": result.attempts,
                            "error_type": result.error_type, "detail": result.detail[:500],
                        })
                    self.store.save_task_usage(task_id, guard.snapshot())
            self.store.save_task_usage(task_id, guard.snapshot())
            if controller is not None:
                width_info = controller.observe(
                    dispatched=len(batch), failed=batch_failures,
                    latencies_ms=batch_latencies)
                width_info["subtask_ids"] = [row["subtask_id"] for row in batch]
                self.store.add_event(task_id, "parallel_width", width_info)
            if paused_reason:
                return self._pause(task_id, paused_reason, guard)
            # A failed subtask is handled at the top of the loop: either repaired by the
            # deterministic replanner or reported as a task failure.

    def _emit_budget_warning(self, task_id: str, guard: RunGuard) -> None:
        warning = guard.budget_warning()
        if warning:
            self.store.add_event(task_id, "budget_warning", warning)

    def _run_subtask(self, task_id: str, goal: str, plan: Plan, spec_dict: dict[str, Any],
                     completed_results: dict[str, dict[str, Any]], guard: RunGuard,
                     policy: Policy, seed: int) -> SubtaskResult:
        subtask = Subtask.from_dict(spec_dict)
        spec = self.factory.create(subtask)
        dep_results = {dep: completed_results[dep] for dep in subtask.depends_on
                       if dep in completed_results}
        cache_key: str | None = None
        if subtask.kind != "synthesize":
            cache_key = result_cache_key(subtask, dep_results)
            cached = self.store.get_cached_result(cache_key)
            if cached is not None:
                saved_prompt = int(cached.get("prompt_tokens") or 0)
                saved_completion = int(cached.get("completion_tokens") or 0)
                self.store.add_event(task_id, "cache_hit", {
                    "subtask_id": subtask.id, "cache_key": cache_key[:16],
                    "saved_prompt_tokens": saved_prompt,
                    "saved_completion_tokens": saved_completion,
                    "saved_tokens": saved_prompt + saved_completion,
                })
                return SubtaskResult(
                    subtask_id=subtask.id, answer=str(cached.get("answer") or ""),
                    verified=True,
                    detail=str(cached.get("detail") or "cached verified result"),
                    agent=str(cached.get("agent") or spec.role),
                    model="cache", prompt_variant=str(cached.get("prompt_variant") or "cache"),
                    attempts=0, cached=True,
                )
        dep_context = []
        for item in plan.subtasks:
            if item.id in dep_results:
                dep_context.append({
                    "id": item.id, "kind": item.kind, "part_label": item.part_label,
                    "answer": dep_results[item.id].get("answer", ""),
                })
        # Structured multi-part workers receive only their self-contained scope; embedding the
        # full numbered goal in every prompt makes token use grow as O(n^2) in the part count.
        if plan.planner == "structured" and len(plan.subtasks) > 1:
            prompt_goal = (
                f"Structured multi-part task with {len(plan.subtasks) - 1} independent parts. "
                f"Solve only subtask {subtask.id}; the deterministic integrator combines verified "
                "part results."
            )
        else:
            prompt_goal = goal
        worker = Worker(
            task_id=task_id, goal=goal, plan=plan, subtask=subtask, spec=spec,
            router=self.router, prompts=self.prompts, memory=self.memory, store=self.store,
            policy=policy, guard=guard, seed=seed_for(seed, task_id, subtask.id),
            prompt_goal=prompt_goal,
            seed_origin=f"task_seed={seed};task_id={task_id};subtask_id={subtask.id}",
        )
        result = worker.run(dep_results, dep_context)
        if result.verified and cache_key is not None:
            self.store.put_cached_result(
                cache_key, subtask_kind=subtask.kind, answer=result.answer,
                detail=result.detail, agent=result.agent, model=result.model,
                prompt_variant=result.prompt_variant,
                prompt_tokens=result.prompt_tokens,
                completion_tokens=result.completion_tokens,
            )
        return result

    # ------------------------------------------------------------- terminal
    def _finalize(self, task_id: str, plan: Plan, states: dict[str, dict[str, Any]],
                  guard: RunGuard) -> dict[str, Any]:
        root_result = states[plan.root_id].get("result") or {}
        answer = str(root_result.get("answer", "")).strip()
        usage = guard.snapshot()
        self.store.update_task(
            task_id=task_id, status=TaskStatus.COMPLETED.value, answer=answer, score=1.0,
            error=None, usage_json=json.dumps(usage.to_dict()),
        )
        self.store.add_event(task_id, "task_completed", {
            "answer_preview": answer[:300], "usage": usage.to_dict(),
        })
        task = self.store.get_task(task_id)
        if task is not None:
            self.memory.record_episode(task_id, task["goal"], plan, answer, usage.to_dict())
        return task or {}

    def _fail(self, task_id: str, subtask_id: str, error: str,
              guard: RunGuard) -> dict[str, Any]:
        usage = guard.snapshot()
        message = f"{subtask_id}: {error}"[:1500]
        self.store.update_task(task_id=task_id, status=TaskStatus.FAILED.value, error=message,
                               usage_json=json.dumps(usage.to_dict()))
        self.store.add_event(task_id, "task_failed", {
            "subtask_id": subtask_id, "error": error[:600], "usage": usage.to_dict(),
        })
        return self.store.get_task(task_id) or {}

    def _pause(self, task_id: str, reason: str, guard: RunGuard) -> dict[str, Any]:
        usage = guard.snapshot()
        self.store.update_task(task_id=task_id, status=TaskStatus.PAUSED.value,
                               error=f"paused: {reason}"[:1500],
                               usage_json=json.dumps(usage.to_dict()))
        self.store.add_event(task_id, "task_paused", {
            "reason": reason, "usage": usage.to_dict(),
        })
        return self.store.get_task(task_id) or {}
