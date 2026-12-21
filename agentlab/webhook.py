"""Best-effort webhook notification for finished queue jobs."""
from __future__ import annotations

import json
import urllib.request
from typing import Any, Callable

DEFAULT_WEBHOOK_TIMEOUT = 2.0


def build_job_event(job: dict[str, Any], *, status: str | None = None,
                    task_id: str | None = None, error: str | None = None) -> dict[str, Any]:
    """Build the JSON payload sent for a finished queue job."""
    return {
        "event": "job_finished",
        "job_id": job.get("id"),
        "kind": job.get("kind"),
        "label": job.get("label"),
        "status": status if status is not None else job.get("status"),
        "result_task_id": task_id if task_id is not None else job.get("result_task_id"),
        "error": error if error is not None else job.get("error"),
    }


def post_job_event(url: str | None, job: dict[str, Any], *, status: str | None = None,
                   task_id: str | None = None, error: str | None = None,
                   timeout: float = DEFAULT_WEBHOOK_TIMEOUT,
                   opener: Callable[..., Any] = urllib.request.urlopen) -> dict[str, Any]:
    """POST a job event to an HTTP(S) endpoint. Never raises on delivery failure."""
    target = str(url or "").strip()
    if not target:
        return {"ok": False, "status": None, "error": "webhook url is empty"}
    if not target.lower().startswith(("http://", "https://")):
        return {"ok": False, "status": None, "error": "webhook url must use http:// or https://"}
    payload = build_job_event(job, status=status, task_id=task_id, error=error)
    body = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    request = urllib.request.Request(
        target, data=body, method="POST",
        headers={"Content-Type": "application/json", "User-Agent": "AgentLab-webhook/1"})
    try:
        with opener(request, timeout=max(0.1, float(timeout))) as response:
            code = getattr(response, "status", None)
            if code is None and hasattr(response, "getcode"):
                code = response.getcode()
        return {"ok": True, "status": int(code) if code is not None else None,
                "error": None}
    except Exception as exc:  # webhook delivery must never block the worker
        return {"ok": False, "status": None, "error": f"{type(exc).__name__}: {exc}"[:300]}
