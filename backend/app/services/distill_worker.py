"""Resumable distillation worker with explicit task lifecycle and safe retries."""
from __future__ import annotations

import json
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any, Callable

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import DistillTask, ModelConfig, PromptVersion, Question, QuestionVersion
from app.services import ai_credentials
from app.services.knowledge_aggregation_service import (
    aggregate_task,
    ensure_review_flags,
    evaluate_distillation,
)

ModelClient = Callable[[dict[str, Any]], dict[str, Any]]

ACTIVE_STATUSES = ("pending", "running", "paused", "review_required")
RETRYABLE_STATUSES = ("failed", "cancelled")
# A payload that fails the ten-section contract or carries an uncertainty flag
# is parked here instead of being auto-approved.
REVIEW_REQUIRED_STATUS = "review_required"


def _now() -> datetime:
    return datetime.now()


def _json_loads(value: Any) -> Any:
    if value is None:
        return {}
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(str(value))
    except (TypeError, ValueError):
        return {}


def _default_client(db: Session, task: DistillTask) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """Build an OpenAI-compatible client; deliberately no-op when unconfigured."""
    model = db.scalar(select(ModelConfig).where(ModelConfig.id == task.model_config_id)) if task.model_config_id else None
    prompt = db.scalar(select(PromptVersion).where(PromptVersion.id == task.prompt_version_id)) if task.prompt_version_id else None
    base_url = str(getattr(model, "base_url", None) or ai_credentials.get_base_url() or "").strip()
    # A model config names an env var; the UI-stored key is the fallback.
    env_name = str(getattr(model, "api_key_env", None) or "").strip()
    api_key = (os.getenv(env_name) or "").strip() if env_name else ""
    api_key = api_key or ai_credentials.get_api_key()
    model_name = str(
        getattr(model, "name", None) or task.model_name or ai_credentials.get_model() or ""
    )
    system_prompt = str(getattr(prompt, "content", None) or "基于官方解析生成知识点卡片；不得编造答案。")
    if not (base_url and api_key and model_name):
        raise RuntimeError("no configured model; queue left pending")

    def client(payload: dict[str, Any]) -> dict[str, Any]:
        import urllib.request

        body = json.dumps(
            {
                "model": model_name,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
                ],
                "temperature": 0.2,
            },
            ensure_ascii=False,
        ).encode("utf-8")
        request = urllib.request.Request(
            f"{base_url.rstrip('/')}/chat/completions",
            data=body,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=int(settings.ai_timeout_seconds)) as response:
            data = json.loads(response.read().decode("utf-8"))
        content = str(data["choices"][0]["message"]["content"])
        try:
            return json.loads(content)
        except ValueError:
            return {"raw_markdown": content}

    return client


def _task_review_flags(task: DistillTask) -> list[Any]:
    """Review flags stored on the task payload, safe for any JSON shape."""
    payload = _json_loads(task.output_json)
    if not isinstance(payload, dict):
        return []
    flags = payload.get("review_flags")
    return list(flags) if isinstance(flags, list) else []


def list_tasks(
    db: Session, status: str | None = None, qid: str | None = None, limit: int = 100
) -> list[dict[str, Any]]:
    stmt = select(DistillTask, Question.qid).outerjoin(Question, DistillTask.question_id == Question.id)
    if status:
        stmt = stmt.where(DistillTask.status == status)
    if qid:
        stmt = stmt.where(Question.qid == qid)
    rows = db.execute(stmt.order_by(DistillTask.priority.desc(), DistillTask.id).limit(int(limit))).all()
    return [
        {
            "id": int(task.id),
            "task_id": int(task.id),
            "qid": row_qid,
            "question_id": task.question_id,
            "question_version_id": task.question_version_id,
            "question_version_no": getattr(task, "question_version_no", None),
            "status": task.status,
            "task_type": getattr(task, "task_type", "distill"),
            "source_id": getattr(task, "source_id", None),
            "model_name": getattr(task, "model_name", None),
            "prompt_version_name": getattr(task, "prompt_version_name", None),
            "retry_count": int(getattr(task, "retry_count", 0) or 0),
            "error_message": task.error_message,
            "review_status": getattr(task, "review_status", None),
            "review_flags": (
                _task_review_flags(task)
                if task.status == REVIEW_REQUIRED_STATUS
                else []
            ),
            "created_at": task.created_at.isoformat() if task.created_at else None,
            "started_at": task.started_at.isoformat() if getattr(task, "started_at", None) else None,
            "completed_at": task.completed_at.isoformat() if getattr(task, "completed_at", None) else None,
        }
        for task, row_qid in rows
    ]


def _claim(db: Session, task: DistillTask, worker_id: str) -> bool:
    if getattr(task, "locked_by", None) and task.locked_by != worker_id:
        return False
    task.status = "running"
    task.locked_by = worker_id
    task.started_at = _now()
    task.error_message = None
    db.flush()
    return True


def _task_payload(db: Session, task: DistillTask) -> dict[str, Any]:
    """Build the model input payload for one claimed task.

    Args:
        db: Active session.
        task: Claimed task.

    Returns:
        The ``input_json`` payload enriched with the question snapshot fields.
    """
    question = db.get(Question, task.question_id) if task.question_id else None
    version = db.get(QuestionVersion, task.question_version_id) if task.question_version_id else None
    payload = dict(_json_loads(task.input_json))
    payload.setdefault("qid", getattr(question, "qid", None))
    payload.setdefault("stem", getattr(question, "stem", ""))
    payload.setdefault("answer", getattr(question, "answer", ""))
    payload.setdefault(
        "explanation",
        (getattr(version, "explanation_snapshot", None) or getattr(question, "explanation", "") or ""),
    )
    return payload


def _call_model(client: ModelClient, payload: dict[str, Any]) -> dict[str, Any] | Exception:
    """Call the model client; failures are returned, never raised across threads.

    Args:
        client: Model client callable.
        payload: Model input payload.

    Returns:
        The decoded model output, or the exception that prevented it.
    """
    try:
        result = client(payload)
    except Exception as exc:  # noqa: BLE001 - re-raised by the caller's failure path
        return exc
    if not isinstance(result, dict):
        return ValueError("model client must return a dict")
    return result


def _fail_task(db: Session, task: DistillTask, exc: BaseException) -> str:
    """Record a failure, bump the retry counter and schedule the backoff."""
    task.error_message = str(exc)[:2000]
    task.retry_count = int(getattr(task, "retry_count", 0) or 0) + 1
    task.status = "failed"
    task.completed_at = _now()
    task.locked_by = None
    if task.retry_count < int(getattr(task, "max_retries", 3) or 3):
        task.next_run_at = _now() + timedelta(seconds=30 * task.retry_count)
    db.flush()
    return "failed"


def _apply_result(db: Session, task: DistillTask, result: dict[str, Any] | Exception) -> str:
    """Validate one model result and move the task to success/review_required.

    A dict only becomes ``success`` when the ten-section validation passes and no
    review flag fired; everything else is parked in ``review_required`` with the
    reason stored on the task so the admin queue can show it.

    Args:
        db: Active session.
        task: Task that already produced ``result``.
        result: Model output or the exception raised while calling the model.

    Returns:
        One of ``success``/``review_required``/``failed``.
    """
    if isinstance(result, Exception):
        return _fail_task(db, task, result)
    question = db.get(Question, task.question_id) if task.question_id else None
    try:
        # Evaluation runs first so the persisted flag list is exactly the one the
        # status decision was based on; ``ensure_review_flags`` then writes that
        # same list back into the payload for the review queue and the audit trail.
        verdict = evaluate_distillation(result, question=question)
        ensure_review_flags(result, question=question)
        result["review_flags"] = list(verdict["flags"])
        task.output_json = json.dumps(result, ensure_ascii=False)
        task.completed_at = _now()
        task.locked_by = None
        if not verdict["ok"]:
            reason = "review_required: " + "; ".join(verdict["reasons"])
            task.status = REVIEW_REQUIRED_STATUS
            task.error_message = reason[:2000]
            db.flush()
            return REVIEW_REQUIRED_STATUS
        task.status = "success"
        task.error_message = None
        aggregate_task(db, task)
        db.flush()
        return "success"
    except Exception as exc:
        return _fail_task(db, task, exc)


def _run_one(db: Session, task: DistillTask, client: ModelClient, worker_id: str) -> str:
    """Run one task serially: claim → model call → validation → aggregation."""
    if not _claim(db, task, worker_id):
        return "locked"
    return _apply_result(db, task, _call_model(client, _task_payload(db, task)))


def run_pending(
    db: Session,
    limit: int = 10,
    concurrency: int = 1,
    model_client: ModelClient | None = None,
    allow_local: bool = False,
    worker_id: str | None = None,
) -> dict[str, Any]:
    """Process pending tasks; ``concurrency`` fans the model calls out to a pool.

    Claims, validation and aggregation always stay on the caller's session
    (request-scoped sessions and SQLite are not thread safe); only the expensive
    model/HTTP call runs in parallel, so ``concurrency > 1`` genuinely overlaps
    model latency while the database work stays serial and ordered.

    Args:
        db: Active session; the caller owns commit/rollback.
        limit: Maximum number of pending tasks to take in this round.
        concurrency: Maximum number of in-flight model calls (``<= 1`` serial).
        model_client: Optional model callable; defaults to the configured model.
        allow_local: Allow the default client when a model is configured.
        worker_id: Claim identity, generated when omitted.

    Returns:
        Counters plus ``concurrency`` and ``mode`` (``serial``/``parallel``).
    """
    wid = worker_id or uuid.uuid4().hex[:12]
    workers = max(1, int(concurrency or 1))
    tasks = list(
        db.scalars(
            select(DistillTask)
            .where(DistillTask.status == "pending")
            .order_by(DistillTask.priority.desc(), DistillTask.id)
            .limit(int(limit))
        )
    )
    result = {
        "pending": len(tasks),
        "processed": 0,
        "success": 0,
        "failed": 0,
        "skipped": 0,
        "review_required": 0,
        "model_configured": bool(model_client) or ai_credentials.is_enabled(),
        "concurrency": workers,
        "mode": "serial",
    }
    if not tasks:
        return result
    if model_client is None:
        if not allow_local or not ai_credentials.is_enabled():
            result["reason"] = "no configured model; queue left pending"
            return result
        try:
            model_client = _default_client(db, tasks[0])
        except RuntimeError as exc:
            result["reason"] = str(exc)
            return result

    prepared: list[tuple[DistillTask, dict[str, Any]]] = []
    statuses: list[str] = []
    for task in tasks:
        if not _claim(db, task, wid):
            statuses.append("locked")
            continue
        prepared.append((task, _task_payload(db, task)))
    db.flush()

    outputs: dict[int, dict[str, Any] | Exception] = {}
    if workers > 1 and len(prepared) > 1:
        result["mode"] = "parallel"
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {
                int(task.id): pool.submit(_call_model, model_client, payload)
                for task, payload in prepared
            }
            for task, _payload in prepared:
                outputs[int(task.id)] = futures[int(task.id)].result()
    for task, payload in prepared:
        task_id = int(task.id)
        if task_id not in outputs:
            # Only tasks that were not already submitted to the pool (serial
            # mode or a single claimed task) call the model here; a plain
            # ``setdefault`` would evaluate the call eagerly on the main thread.
            outputs[task_id] = _call_model(model_client, payload)
        statuses.append(_apply_result(db, task, outputs[task_id]))

    for status in statuses:
        result[status] = result.get(status, 0) + 1
        if status in ("success", REVIEW_REQUIRED_STATUS):
            result["processed"] += 1
        elif status == "failed":
            result["failed"] += 1
        else:
            # ``locked`` (claimed by another worker) and unknown outcomes only
            # count as skipped; they must never inflate the success counter.
            result["skipped"] += 1
    return result


def _get_task(db: Session, task_id: int) -> DistillTask:
    from app.errors import NotFoundError

    task = db.get(DistillTask, int(task_id))
    if task is None:
        raise NotFoundError("distill task not found")
    return task


def retry_task(db: Session, task_id: int) -> dict[str, Any]:
    task = _get_task(db, task_id)
    task.status = "pending"
    task.error_message = None
    task.next_run_at = None
    task.retry_count = 0
    task.completed_at = None
    task.locked_by = None
    db.flush()
    return {"task_id": int(task.id), "status": task.status}


def pause_task(db: Session, task_id: int) -> dict[str, Any]:
    task = _get_task(db, task_id)
    if task.status in ("success", "cancelled"):
        from app.errors import BadRequestError

        raise BadRequestError(f"cannot pause a {task.status} task")
    task.status = "paused"
    task.paused_at = _now()
    task.locked_by = None
    db.flush()
    return {"task_id": int(task.id), "status": task.status}


def resume_task(db: Session, task_id: int) -> dict[str, Any]:
    task = _get_task(db, task_id)
    if task.status not in ("paused", "failed", "cancelled"):
        from app.errors import BadRequestError

        raise BadRequestError(f"cannot resume a {task.status} task")
    task.status = "pending"
    task.paused_at = None
    task.next_run_at = None
    db.flush()
    return {"task_id": int(task.id), "status": task.status}


def cancel_task(db: Session, task_id: int) -> dict[str, Any]:
    task = _get_task(db, task_id)
    task.status = "cancelled"
    task.cancelled_at = _now()
    task.locked_by = None
    db.flush()
    return {"task_id": int(task.id), "status": task.status}


def approve_task(
    db: Session, task_id: int, reviewer: str, note: str | None = None
) -> dict[str, Any]:
    """Human approval of a ``review_required`` task.

    Approval is the only path that lets a flagged payload reach aggregation:
    the stored ``output_json`` is kept as-is (the reviewer accepts it), the task
    becomes ``success`` and its knowledge card version is created pending
    publication — exactly like an unflagged distill.

    Args:
        db: Active session; the caller owns commit/rollback.
        task_id: Distill task primary key.
        reviewer: Reviewer identity for the audit fields.
        note: Optional reviewer note stored on the task.

    Returns:
        ``{"task_id", "status", "review_status", "reviewed_by"}``.

    Raises:
        BadRequestError: when the task is not awaiting review or has no payload.
        NotFoundError: when the task does not exist.
    """
    from app.errors import BadRequestError

    task = _get_task(db, task_id)
    if task.status != REVIEW_REQUIRED_STATUS:
        raise BadRequestError(f"cannot approve a {task.status} task")
    payload = _json_loads(task.output_json)
    if not isinstance(payload, dict) or not payload:
        raise BadRequestError("task has no distill payload to approve")
    payload["review_flags"] = list(payload.get("review_flags") or [])
    if note:
        payload["review_note"] = str(note)
    task.output_json = json.dumps(payload, ensure_ascii=False)
    try:
        aggregate_task(db, task)
    except Exception as exc:  # noqa: BLE001 - the caller rolls back the session
        raise BadRequestError(f"aggregation failed after approval: {exc}") from exc
    task.status = "success"
    task.review_status = "approved"
    task.reviewed_by = reviewer
    task.reviewed_at = _now()
    task.completed_at = _now()
    task.error_message = None
    task.locked_by = None
    db.flush()
    return {
        "task_id": int(task.id),
        "status": task.status,
        "review_status": task.review_status,
        "reviewed_by": reviewer,
    }


def reject_task(
    db: Session, task_id: int, reviewer: str, reason: str | None = None
) -> dict[str, Any]:
    """Reject a ``review_required`` task; it stays retryable but never aggregates.

    Args:
        db: Active session; the caller owns commit/rollback.
        task_id: Distill task primary key.
        reviewer: Reviewer identity for the audit fields.
        reason: Optional rejection reason.

    Returns:
        ``{"task_id", "status", "review_status", "reviewed_by"}``.

    Raises:
        BadRequestError: when the task is not awaiting review.
        NotFoundError: when the task does not exist.
    """
    from app.errors import BadRequestError

    task = _get_task(db, task_id)
    if task.status != REVIEW_REQUIRED_STATUS:
        raise BadRequestError(f"cannot reject a {task.status} task")
    task.status = "failed"
    task.review_status = "rejected"
    task.reviewed_by = reviewer
    task.reviewed_at = _now()
    task.completed_at = _now()
    task.error_message = ("review rejected: " + str(reason or "")).strip()[:2000]
    task.locked_by = None
    db.flush()
    return {
        "task_id": int(task.id),
        "status": task.status,
        "review_status": task.review_status,
        "reviewed_by": reviewer,
    }


def reprocess_by_qid(db: Session, qid: str, question_version_id: int | None = None) -> list[dict[str, Any]]:
    from app.services.distill_service import enqueue

    question = db.scalar(select(Question).where(Question.qid == str(qid)))
    if question is None:
        from app.errors import NotFoundError

        raise NotFoundError(f"question qid {qid} not found")
    task = enqueue(
        db,
        int(question.id),
        question_version_id=question_version_id,
        prompt="重新蒸馏：仅处理该 qid 的当前版本。",
    )
    task.status = "pending"
    task.retry_count = 0
    task.error_message = None
    task.next_run_at = None
    db.flush()
    return [{"task_id": int(task.id), "qid": qid, "status": task.status}]


def recover_interrupted(db: Session) -> dict[str, Any]:
    recovered = 0
    for task in db.scalars(select(DistillTask).where(DistillTask.status == "running")):
        if getattr(task, "locked_by", None):
            task.status = "pending"
            task.locked_by = None
            task.next_run_at = None
            recovered += 1
    due = db.scalars(
        select(DistillTask).where(
            DistillTask.status == "failed",
            or_(DistillTask.next_run_at == None, DistillTask.next_run_at <= _now()),  # noqa: E711
        )
    )
    requeued = 0
    for task in due:
        if int(getattr(task, "retry_count", 0) or 0) < int(getattr(task, "max_retries", 3) or 3):
            task.status = "pending"
            task.next_run_at = None
            requeued += 1
    db.flush()
    return {"recovered": recovered, "requeued": requeued}


def process_pending(db: Session) -> dict[str, Any]:
    """Legacy facade used by /admin/distill/process."""
    return run_pending(db, limit=10, allow_local=False)
