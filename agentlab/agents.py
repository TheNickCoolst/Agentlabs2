"""Dynamic agent factory and worker loop with exploration, verification and reflection."""
from __future__ import annotations

import copy
import hashlib
import random
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from .budget import RunGuard
from .memory import Memory
from .models import estimate_tokens
from .planner import compose_answer
from .prompts import (
    PromptRegistry, bound_lesson_records, build_user_prompt, compose_system_prompt,
)
from .router import ModelRouter
from .store import Store
from .types import (
    AgentSpec, BudgetPaused, ModelError, ModelRequest, Plan, Policy, Subtask, SubtaskResult,
    VerificationResult,
)
from .verification import verify_subtask

def retry_expectation(detail: str) -> tuple[str, str]:
    """Split a verifier failure into expected and received parts for trace events."""
    text = " ".join(str(detail or "").split())
    match = re.search(
        r"expected\s+(?P<expected>.+?)(?:,)?\s+(?:got|received)\s+(?P<received>.+)$",
        text, flags=re.I,
    )
    if match is None:
        return "", ""
    return match.group("expected").strip(), match.group("received").strip()


def compact_feedback(error_type: str, detail: str, limit: int = 160) -> str:
    """Build a one-line retry hint; keep only the key expected/received message."""
    raw = str(detail or "unknown failure")
    lines = [" ".join(line.split()) for line in raw.splitlines() if line.strip()]
    if not lines:
        lines = [" ".join(raw.split())]
    relevant = lines[-1]
    for line in reversed(lines):
        if re.search(r"expected|got|received|must|invalid", line, flags=re.I):
            relevant = line
            break
    expected, received = retry_expectation(relevant)
    if expected or received:
        parts = []
        if expected:
            parts.append(f"expected {expected}")
        if received:
            parts.append(f"got {received}")
        relevant = "; ".join(parts)
    text = relevant or lines[-1]
    if len(text) > limit:
        text = text[: limit - 3].rstrip() + "..."
    return (f"Previous attempt failed ({error_type}): {text}\n"
            "Correct the specific issue and satisfy verification before answering.")


ROLE_BY_KIND = {
    "calculate": ("Quantitative Analyst", ["calculator"]),
    "text_stats": ("Text Analyst", ["text_stats"]),
    "text_transform": ("Text Transformer", ["text_transform"]),
    "dataset": ("Data Analyst", ["dataset"]),
    "logic": ("Logical Reasoner", ["logic"]),
    "units": ("Unit Analyst", ["units"]),
    "datetime": ("Date Analyst", ["datetime"]),
    "percent": ("Percent Analyst", ["percent"]),
    "statistics": ("Statistics Analyst", ["statistics"]),
    "csv": ("CSV Analyst", ["csv_table"]),
    "regex": ("Regex Analyst", ["regex_search"]),
    "hash": ("Hash Analyst", ["hash_text"]),
    "sort": ("Sort Analyst", ["sort_median"]),
    "code": ("Software Engineer", ["python_sandbox"]),
    "synthesize": ("Integrator", []),
    "general": ("Generalist", []),
}


class AgentFactory:
    """Creates a specialised, least-privilege agent spec for each subtask."""

    def create(self, subtask: Subtask) -> AgentSpec:
        role, tools = ROLE_BY_KIND.get(subtask.kind, ROLE_BY_KIND["general"])
        return AgentSpec(
            name=f"{role}::{subtask.id}", role=role, kind=subtask.kind,
            system_prompt="", allowed_tools=list(tools), subtask_id=subtask.id,
        )


class Worker:
    """Executes one subtask. Verifier feedback drives bounded retries and reflections."""

    def __init__(self, *, task_id: str, goal: str, plan: Plan, subtask: Subtask,
                 spec: AgentSpec, router: ModelRouter, prompts: PromptRegistry,
                 memory: Memory, store: Store,                  policy: Policy, guard: RunGuard, seed: int,
                 prompt_goal: str | None = None, seed_origin: str = ""):
        self.task_id = task_id
        self.goal = goal
        self.prompt_goal = prompt_goal if prompt_goal is not None else goal
        self.plan = plan
        self.subtask = subtask
        self.spec = spec
        self.router = router
        self.prompts = prompts
        self.memory = memory
        self.store = store
        self.policy = policy
        self.guard = guard
        self.seed = seed
        self.seed_origin = seed_origin
        self.dep_results: dict[str, dict[str, Any]] = {}

    def run(self, dep_results: dict[str, dict[str, Any]], dep_context: list[dict[str, Any]]) -> SubtaskResult:
        self.dep_results = dep_results
        if self.subtask.kind == "synthesize":
            return self._run_integrator()
        rng = random.Random(self.seed)
        base_k = max(1, int(self.policy.explore.get(self.subtask.kind, 1)))
        max_attempts = self.guard.budget.max_attempts
        first_query = f"{self.subtask.instruction} {self.subtask.inputs}"
        bounded_lessons = bound_lesson_records(
            self.memory.lessons_with_keys(self.subtask.kind, limit=3, query=first_query))
        lesson_keys = [key for key, _ in bounded_lessons]
        lessons = [text for _, text in bounded_lessons]
        feedback = ""
        last_signature = ""
        last_error_type = ""
        last_detail = ""
        last_model = ""
        last_variant = ""
        attempts_done = 0
        for retry_round in range(max_attempts):
            self.guard.ensure_model_call()
            attempts_done += 1
            k = base_k if retry_round == 0 else 1
            variants: list[str] = []
            for _ in range(k):
                variants.append(self.prompts.choose(
                    self.spec.role, rng, exclude=variants, exploit=(retry_round > 0)))
            if k == 1:
                outcomes = [self._attempt(0, variants[0], retry_round, dep_context,
                                          feedback, lessons)]
            else:
                with ThreadPoolExecutor(max_workers=min(k, 4)) as pool:
                    futures = [
                        pool.submit(self._attempt, j, variant, retry_round, dep_context,
                                    feedback, lessons)
                        for j, variant in enumerate(variants)
                    ]
                    outcomes = [future.result() for future in futures]
            verified = [o for o in outcomes if o["verified"]]
            self.memory.record_lesson_outcomes(lesson_keys, self.subtask.kind, bool(verified))
            if verified:
                chosen = self._choose_verified(verified)
                if retry_round > 0 and last_signature:
                    fix = (f"On retry, prompt variant '{chosen['variant']}' with verifier "
                           f"feedback produced a valid result.")
                    self.memory.record_recovery(self.task_id, self.subtask.kind,
                                                last_signature, fix)
                return SubtaskResult(
                    subtask_id=self.subtask.id, answer=chosen["answer"], verified=True,
                    detail=chosen["detail"], agent=self.spec.role, model=chosen["model"],
                    prompt_variant=chosen["variant"], attempts=attempts_done,
                    prompt_tokens=int(chosen.get("prompt_tokens", 0)),
                    completion_tokens=int(chosen.get("completion_tokens", 0)),
                    latency_ms=float(chosen.get("latency_ms", 0.0)),
                )
            last_model = outcomes[0].get("model", "")
            last_variant = outcomes[0].get("variant", "")
            first_failure = outcomes[0]
            last_detail = first_failure.get("error") or first_failure.get("detail") or "unknown failure"
            last_error_type = "backend" if first_failure.get("error") else "verification"
            last_signature = self.memory.record_failure(
                self.task_id, self.subtask.kind, last_error_type, last_detail)
            feedback = compact_feedback(last_error_type, last_detail)
            bounded_lessons = bound_lesson_records(
                self.memory.lessons_with_keys(self.subtask.kind, limit=3,
                                              query=last_detail))
            lesson_keys = [key for key, _ in bounded_lessons]
            lessons = [text for _, text in bounded_lessons]
            expected, received = retry_expectation(last_detail)
            retry_reason = {
                "subtask_id": self.subtask.id, "attempt": attempts_done,
                "error_type": last_error_type, "reason": last_detail[:300],
                "expected": expected, "received": received,
            }
            if not any(outcome.get("retryable", False) for outcome in outcomes):
                self.store.add_event(self.task_id, "retry_skipped", {
                    **retry_reason, "skip_reason": "non-retryable",
                })
                break
            if retry_round + 1 >= max_attempts:
                self.store.add_event(self.task_id, "retry_skipped", {
                    **retry_reason, "skip_reason": "attempts-exhausted",
                })
                break
            self.store.add_event(self.task_id, "retry_scheduled", {
                **retry_reason, "retry": retry_round + 1,
                "next_attempt": attempts_done + 1,
            })
            if any(outcome.get("error") and outcome.get("retryable") for outcome in outcomes):
                self.router.backoff.wait(retry_round)
        return SubtaskResult(
            subtask_id=self.subtask.id, answer="", verified=False, detail=last_detail[:500],
            agent=self.spec.role, model=last_model, prompt_variant=last_variant,
            attempts=attempts_done, error_type=last_error_type, signature=last_signature,
        )

    @staticmethod
    def _choose_verified(verified: list[dict[str, Any]]) -> dict[str, Any]:
        """Majority vote among independently verified candidates; ties keep the first."""
        order: list[str] = []
        counts: dict[str, int] = {}
        for outcome in verified:
            key = re.sub(r"\s+", " ", outcome["answer"].strip())
            if key not in counts:
                counts[key] = 0
                order.append(key)
            counts[key] += 1
        best_key = max(order, key=lambda key: (counts[key], -order.index(key)))
        for outcome in verified:
            if re.sub(r"\s+", " ", outcome["answer"].strip()) == best_key:
                return outcome
        return verified[0]

    def _run_integrator(self) -> SubtaskResult:
        answer = compose_answer(self.plan, self.dep_results)
        verification = verify_subtask(self.subtask, answer, self.plan, self.dep_results)
        self.guard.add_tool_calls(1)
        return SubtaskResult(
            subtask_id=self.subtask.id, answer=answer, verified=verification.passed,
            detail=verification.message, agent=self.spec.role, model="deterministic",
            prompt_variant="none", attempts=1,
            error_type="" if verification.passed else "verification",
        )

    def _attempt(self, candidate_index: int, variant: str, retry_round: int,
                 dep_context: list[dict[str, Any]], feedback: str,
                 lessons: list[str]) -> dict[str, Any]:
        request_inputs = copy.deepcopy(self.subtask.inputs)
        system_prompt = compose_system_prompt(self.spec, variant)
        user_prompt = build_user_prompt(
            goal=self.prompt_goal, subtask=self.subtask, context=dep_context,
            feedback=feedback, lessons=lessons,
        )
        request = ModelRequest(
            role=self.spec.role, kind=self.subtask.kind,
            instruction=self.subtask.instruction, system_prompt=system_prompt,
            user_prompt=user_prompt, goal=self.goal, inputs=request_inputs,
            context=dep_context, prompt_variant=variant,
            seed=self.seed + retry_round * 101 + candidate_index,
            temperature=0.0, max_output_tokens=1024 if self.subtask.kind == "general" else 512,
            requires_general=(self.subtask.kind == "general"),
        )
        attempt_no = retry_round + 1
        seed_origin = (f"{self.seed_origin or f'worker_seed={self.seed}'}"
                       f";retry={retry_round};candidate={candidate_index}")
        # Reserve tokens (estimated prompt + maximum completion) and worst-case cost before the
        # call. Parallel candidates then cannot jointly exceed the run budget.
        prompt_estimate = estimate_tokens(system_prompt + "\n" + user_prompt)
        reserve_cost = 0.0
        try:
            reserve_cost = self.router.cost_upper_bound(
                request, self.guard.remaining_cost(), prompt_estimate, request.max_output_tokens)
        except BudgetPaused:
            raise
        except ModelError:
            reserve_cost = 0.0
        reservation = self.guard.reserve_model_call(
            prompt_estimate, request.max_output_tokens, reserve_cost)
        try:
            response = self.router.complete(
                request, remaining_cost_usd=self.guard.remaining_cost() + reservation[1])
        except BudgetPaused:
            self.guard.release_model_call(reservation)
            raise
        except ModelError as exc:
            self.guard.release_model_call(reservation)
            model_name = exc.model or "none"
            self.store.add_attempt(
                task_id=self.task_id, subtask_id=self.subtask.id, role=self.spec.role,
                model=model_name, prompt_variant=variant, attempt_no=attempt_no,
                prompt_tokens=0, completion_tokens=0, cost_usd=0.0, latency_ms=0.0,
                verified=False, reward=0.0, error=str(exc), output_text=None,
                prompt_chars=len(system_prompt) + 1 + len(user_prompt),
                completion_chars=0, estimator_version="error",
                seed=int(request.seed), seed_origin=seed_origin,
            )
            self.prompts.update(self.spec.role, variant, False, 0.0)
            self.store.record_model_trial(model_name, self.spec.role, False, 0.0, 0.0)
            return {
                "variant": variant, "verified": False, "answer": "", "detail": str(exc),
                "error": str(exc), "retryable": bool(exc.retryable), "model": model_name,
                "prompt_tokens": 0, "completion_tokens": 0, "latency_ms": 0.0,
            }
        except BaseException:
            self.guard.release_model_call(reservation)
            raise
        self.guard.settle_model_call(
            reservation, prompt_tokens=response.prompt_tokens,
            completion_tokens=response.completion_tokens, cost_usd=response.cost_usd,
            latency_ms=response.latency_ms,
        )
        warning = self.guard.budget_warning()
        if warning:
            self.store.add_event(self.task_id, "budget_warning", warning)
        self.guard.add_tool_calls(1)
        try:
            verification = verify_subtask(self.subtask, response.text, self.plan, self.dep_results)
        except Exception as exc:  # verifier bug: do not silently pass, do not retry blindly
            verification = VerificationResult(False, 0.0, f"verifier crashed: {exc}")
            retryable = False
        else:
            retryable = True
        self.store.add_attempt(
            task_id=self.task_id, subtask_id=self.subtask.id, role=self.spec.role,
            model=response.model, prompt_variant=variant, attempt_no=attempt_no,
            prompt_tokens=response.prompt_tokens, completion_tokens=response.completion_tokens,
            cost_usd=response.cost_usd, latency_ms=response.latency_ms,
            verified=verification.passed, reward=verification.score,
            error=None if verification.passed else verification.message,
            output_text=response.text,
            prompt_chars=len(system_prompt) + 1 + len(user_prompt),
            completion_chars=len(response.text or ""),
            estimator_version=response.estimator_version,
            seed=int(request.seed), seed_origin=seed_origin,
        )
        self.prompts.update(self.spec.role, variant, verification.passed, verification.score)
        self.store.record_model_trial(response.model, self.spec.role, verification.passed,
                                      response.cost_usd, response.latency_ms)
        return {
            "variant": variant, "verified": verification.passed, "answer": response.text,
            "detail": verification.message, "error": None, "retryable": retryable,
            "model": response.model, "prompt_tokens": int(response.prompt_tokens),
            "completion_tokens": int(response.completion_tokens),
            "latency_ms": float(response.latency_ms),
        }


def seed_for(seed: int, *parts: str) -> int:
    digest = hashlib.sha1("|".join([str(seed), *parts]).encode("utf-8")).hexdigest()
    return int(digest[:8], 16)
