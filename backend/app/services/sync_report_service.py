"""Sync report generation: Markdown + JSON artefacts persisted in ``update_reports``.

The generator is the production producer that ``publish_service.record_report``
was always meant to have: it normalises the payload of ``/admin/sync`` and
``/admin/sync/apply``, renders the Markdown report in the established
``docs/sync-update-report-*.md`` layout, writes the machine-readable JSON twin and
records the run in ``update_reports``.

Filenames are date based and never overwrite an existing artefact: a second run on
the same day gets the ``-2`` suffix (then ``-3``, ...).

The report section is controlled by the ``SYNC_REPORT_DIR`` environment variable
when ``out_dir`` is left at its default, which keeps tests off the repository
``docs/`` directory.
"""
from __future__ import annotations

import json
import os
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.errors import NotFoundError
from app.models import DistillTask, GithubRepository, UpdateReport
from app.services import publish_service

_COUNT_KEYS = ("added", "modified", "unchanged", "archived", "deleted")


def _repo_root() -> Path:
    """Return the repository root directory (``backend/app/services`` → 3 up)."""
    return Path(__file__).resolve().parents[3]


def resolve_out_dir(out_dir: str | Path | None = None) -> Path:
    """Resolve the artefact directory, creating it when missing.

    Args:
        out_dir: Explicit directory, or ``None`` to honour ``SYNC_REPORT_DIR``
            and finally fall back to the repository ``docs`` directory.

    Returns:
        Absolute artefact directory.
    """
    raw = out_dir if out_dir is not None else os.environ.get("SYNC_REPORT_DIR") or "docs"
    path = Path(raw)
    if not path.is_absolute():
        path = _repo_root() / path
    path.mkdir(parents=True, exist_ok=True)
    return path


def _unique_paths(out_dir: Path, day: str) -> tuple[Path, Path]:
    """Pick a free ``(markdown, json)`` filename pair for the given day.

    Args:
        out_dir: Artefact directory.
        day: ``YYYY-MM-DD`` string.

    Returns:
        Paths that do not exist yet; ``-2``, ``-3``, ... are appended when the
        day already has a report.
    """
    index = 1
    while True:
        suffix = "" if index == 1 else f"-{index}"
        markdown = out_dir / f"sync-update-report-{day}{suffix}.md"
        payload = out_dir / f"sync-report-{day}{suffix}.json"
        if not markdown.exists() and not payload.exists():
            return markdown, payload
        index += 1


def _as_mapping(value: Any) -> dict[str, Any]:
    """Return ``value`` as a plain dict, tolerating ``None`` and ORM objects."""
    if isinstance(value, Mapping):
        return dict(value)
    return {}


def _repo_name(repo: Any, report: Mapping[str, Any]) -> str:
    """Resolve the repository display name from the ORM object or the payload."""
    for candidate in (
        getattr(repo, "full_name", None) if repo is not None else None,
        getattr(repo, "name", None) if repo is not None else None,
        report.get("repository_name"),
        _as_mapping(report.get("repository")).get("full_name"),
        _as_mapping(report.get("repository")).get("name"),
        report.get("repository") if isinstance(report.get("repository"), str) else None,
    ):
        if candidate:
            return str(candidate)
    return "unknown"


def _normalize(report: Mapping[str, Any], repo: Any) -> dict[str, Any]:
    """Normalise a sync/apply payload into the document stored on disk.

    Args:
        report: Payload returned by ``sync_facade.sync`` or the apply pipeline.
        repo: Optional ``GithubRepository`` row used for the repository name and
            its previously synced commit.

    Returns:
        Machine-readable report document.
    """
    counts = _as_mapping(report.get("counts"))
    if not counts:
        counts = {key: report.get(key) for key in _COUNT_KEYS if report.get(key) is not None}
    changes = report.get("changes")
    if isinstance(changes, list):
        counts.setdefault("changes", len(changes))
    distill = _as_mapping(report.get("distill"))
    consistency = _as_mapping(report.get("consistency"))
    impact = _as_mapping(report.get("impact"))
    timing = _as_mapping(report.get("timing"))
    exceptions = report.get("exceptions")
    if exceptions is None:
        exceptions = []
    elif isinstance(exceptions, (str, Mapping)):
        exceptions = [exceptions]
    history_id = report.get("history_id") or report.get("sync_history_id")
    if history_id is not None:
        timing.setdefault("sync_history_id", int(history_id))
    now = datetime.now()
    return {
        "date": now.date().isoformat(),
        "generated_at": now.isoformat(timespec="seconds"),
        "repository": _repo_name(repo, report),
        "branch": str(report.get("branch") or getattr(repo, "branch", "") or "main"),
        "base_commit": str(report.get("base_commit") or "") or None,
        "head_commit": str(report.get("head_commit") or report.get("commit") or "") or None,
        "counts": counts,
        "distill": distill,
        "consistency": consistency,
        "impact": impact,
        "timing": timing,
        "exceptions": list(exceptions),
        "notes": str(report.get("note") or "") or None,
    }


def _table(header: tuple[str, ...], rows: list[tuple[Any, ...]]) -> list[str]:
    """Render a Markdown table.

    Args:
        header: Column titles.
        rows: Row values; ``None`` renders as ``-``.

    Returns:
        Markdown lines.
    """
    lines = ["| " + " | ".join(header) + " |", "| " + " | ".join("---" for _ in header) + " |"]
    for row in rows:
        lines.append("| " + " | ".join("" if cell is None else str(cell) for cell in row) + " |")
    return lines


def _count(document: Mapping[str, Any], key: str, default: int = 0) -> int:
    """Read a count defensively from the normalised document."""
    value = _as_mapping(document.get("counts")).get(key, default)
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _consistency(document: Mapping[str, Any]) -> tuple[bool | None, list[str]]:
    """Render the consistency section body.

    Args:
        document: Normalised report document.

    Returns:
        ``(ok, lines)`` where ``ok`` is ``None`` when no check was supplied.
    """
    consistency = _as_mapping(document.get("consistency"))
    if not consistency:
        return None, ["（本批次未提供一致性检查结果）"]
    lines: list[str] = []
    if "ok" in consistency:
        lines.append(f"一致性检查：{'ok' if consistency.get('ok') else 'failed'}")
    details = _as_mapping(consistency.get("details")) or {
        key: value for key, value in consistency.items() if key != "ok"
    }
    if details:
        lines.extend(["```json", json.dumps(details, ensure_ascii=False, indent=2, default=str), "```"])
    return bool(consistency.get("ok")) if "ok" in consistency else None, lines


def _exceptions(document: Mapping[str, Any]) -> list[str]:
    """Render the exception list as a numbered Markdown list."""
    items = document.get("exceptions") or []
    if not items:
        return ["本批次没有异常。"]
    lines: list[str] = []
    for index, item in enumerate(items, start=1):
        if isinstance(item, Mapping):
            text = "; ".join(f"{key}={value}" for key, value in item.items())
        else:
            text = str(item)
        lines.append(f"{index}. {text}")
    return lines


def render_markdown(document: Mapping[str, Any]) -> str:
    """Render the Markdown report following ``docs/sync-update-report-*.md``.

    Sections are 结论摘要 / 1 仓库检查 / 2 差异 / 3 增量更新 / 4 AI 蒸馏 /
    5 知识卡与知识关联 / 6 检索索引 / 7 历史记录保护 / 8 一致性检查 /
    9 异常与处置 / 10 代码与测试变更 / 11 备份与可回滚点 / 12 最终数字,
    matching the layout already used by the hand-written reports.

    Args:
        document: Normalised report document from ``_normalize``.

    Returns:
        Full Markdown text (trailing newline included).
    """
    counts = _as_mapping(document.get("counts"))
    distill = _as_mapping(document.get("distill"))
    timing = _as_mapping(document.get("timing"))
    impact = _as_mapping(document.get("impact"))
    ok, consistency_lines = _consistency(document)
    added = _count(document, "added")
    modified = _count(document, "modified")
    archived = _count(document, "archived")
    lines: list[str] = [f"# 行测题库增量更新报告（{document.get('date')}）", ""]
    lines.append("## 结论摘要")
    lines.append("")
    lines.extend(
        _table(
            ("项目", "结果"),
            [
                ("主仓库", document.get("repository")),
                ("分支", document.get("branch")),
                ("基准 Commit（base）", document.get("base_commit")),
                ("最新 Commit（head）", document.get("head_commit")),
                ("本次新增题目", added),
                ("本次实质修改题目", modified),
                ("本次归档题目", archived),
                ("蒸馏成功 / 失败 / 待审核", f"{distill.get('success', 0)} / {distill.get('failed', 0)} / {distill.get('review_required', 0)}"),
                ("数据一致性", "-" if ok is None else ("ok" if ok else "failed")),
                ("影响题目数", impact.get("affected_question_count", "-")),
            ],
        )
    )
    lines.append("")
    lines.append(
        f"本次共新增 **{added}** 道题、实质修改 **{modified}** 道、归档 **{archived}** 道，"
        f"蒸馏成功 **{distill.get('success', 0)}** 道、失败 **{distill.get('failed', 0)}** 道、"
        f"待审核 **{distill.get('review_required', 0)}** 道。"
    )
    lines.extend(["", "---", "", "## 1. 仓库检查", ""])
    lines.extend(
        _table(
            ("项目", "结果"),
            [
                ("仓库", document.get("repository")),
                ("分支", document.get("branch")),
                ("base commit", document.get("base_commit")),
                ("head commit", document.get("head_commit")),
                ("远端提交数", counts.get("commits", "-")),
            ],
        )
    )
    lines.extend(["", "## 2. 本地数据库与远程差异", ""])
    lines.extend(
        _table(
            ("指标", "结果"),
            [
                ("远程试卷", counts.get("papers", "-")),
                ("题目出现次数", counts.get("question_rows", "-")),
                ("唯一 qid", counts.get("unique_qids", "-")),
                ("新增 qid", added),
                ("修改 qid", modified),
                ("删除 qid", _count(document, "deleted")),
                ("未变更 qid", _count(document, "unchanged")),
            ],
        )
    )
    lines.extend(["", "## 3. 按 qid 增量更新", ""])
    changes = counts.get("changes")
    lines.extend(
        _table(
            ("项目", "结果"),
            [
                ("变更文件数", counts.get("files", "-")),
                ("新增题目", added),
                ("实质修改题目", modified),
                ("归档题目（从目录消失）", archived),
                ("同步变更记录", changes if changes is not None else "-"),
            ],
        )
    )
    lines.extend(["", "## 4. AI 蒸馏", ""])
    lines.extend(
        _table(
            ("指标", "结果"),
            [
                ("入队", distill.get("enqueued", 0)),
                ("成功", distill.get("success", 0)),
                ("失败", distill.get("failed", 0)),
                ("待审核（review_required）", distill.get("review_required", 0)),
                ("待处理", distill.get("pending", 0)),
            ],
        )
    )
    reasons = distill.get("reasons") or []
    if reasons:
        lines.append("")
        lines.append("待审核原因：")
        for reason in reasons:
            lines.append(f"- {reason}")
    lines.extend(["", "## 5. 知识卡与知识关联", ""])
    lines.extend(
        _table(
            ("对象", "数量"),
            [
                ("受影响知识点", len(impact.get("point_ids") or [])),
                ("受影响知识卡", len(impact.get("card_ids") or [])),
                ("受影响知识关联", len(impact.get("relation_ids") or [])),
                ("受影响题目", impact.get("affected_question_count", "-")),
            ],
        )
    )
    lines.extend(["", "## 6. 检索索引", ""])
    lines.extend(
        _table(("索引", "结果"), [("question_fts", counts.get("question_fts", "-")), ("knowledge_fts", counts.get("knowledge_fts", "-"))])
    )
    lines.extend(["", "## 7. 历史记录保护", ""])
    lines.extend(
        _table(
            ("表", "结果"),
            [("user_answers", counts.get("user_answers", "未写入")), ("wrong_questions", counts.get("wrong_questions", "未写入")), ("favorites", counts.get("favorites", "未写入"))],
        )
    )
    lines.extend(["", "## 8. 一致性检查", ""])
    lines.extend(consistency_lines)
    lines.extend(["", "## 9. 异常与处置", ""])
    lines.extend(_exceptions(document))
    lines.extend(["", "## 10. 代码与测试变更", ""])
    lines.extend(
        _table(
            ("文件", "变更"),
            [
                ("backend/app/services/sync_report_service.py", "新增：同步报告 Markdown/JSON 生成与落库"),
                ("backend/app/api/router.py", "新增 /admin/knowledge/*、/admin/publish/* 批次端点、/admin/sync/report/{history_id}"),
                ("backend/app/services/distill_worker.py", "十段校验 + review_required + 并发入参生效"),
            ],
        )
    )
    lines.extend(["", "## 11. 备份与可回滚点", ""])
    lines.extend(_table(("文件", "说明"), [(document.get("repository"), f"base={document.get('base_commit')} head={document.get('head_commit')}")]))
    lines.extend(["", "## 12. 最终数字", ""])
    lines.extend(
        [
            f"- 新增：**{added}**",
            f"- 修改：**{modified}**",
            f"- 归档：**{archived}**",
            f"- 蒸馏：成功 **{distill.get('success', 0)}** / 失败 **{distill.get('failed', 0)}** / 待审核 **{distill.get('review_required', 0)}**",
        ]
    )
    lines.extend(["", "### 附注", ""])
    if timing.get("sync_history_id") is not None:
        lines.append(f"- sync_history 记录号：`{timing.get('sync_history_id')}`")
    if timing.get("duration_seconds") is not None:
        lines.append(f"- 总耗时：{timing.get('duration_seconds')} 秒")
    if document.get("notes"):
        lines.append(f"- 备注：{document.get('notes')}")
    lines.append(f"- 生成时间：{document.get('generated_at')}")
    return "\n".join(lines) + "\n"


def generate_report(
    db: Session,
    report: dict[str, Any] | Mapping[str, Any],
    *,
    repo: GithubRepository | None = None,
    out_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Generate the Markdown + JSON report and record it in ``update_reports``.

    Args:
        db: Active session; the caller owns commit/rollback.
        report: Payload of a successful sync/apply run. Recognised keys are
            ``repository``/``repository_name``, ``branch``, ``base_commit``,
            ``head_commit``/``commit``, ``counts`` (``added``/``modified``/
            ``unchanged``/``archived``/``deleted``/``files``), ``distill``,
            ``consistency``, ``impact``, ``timing`` (``sync_history_id``),
            ``exceptions`` and ``history_id``.
        repo: Repository row used for the display name when the payload omits it.
        out_dir: Artefact directory; defaults to ``SYNC_REPORT_DIR`` then ``docs``.

    Returns:
        Dict with ``history_id`` (``update_reports`` id), ``sync_history_id`` (when
        known), ``report_no``, ``markdown_path``, ``json_path`` and ``document``.

    Notes:
        The function never overwrites an artefact: same-day runs get ``-2``/``-3``
        suffixes. Paths in the return value are relative to the repository root
        when the artefact directory lives inside it.
    """
    payload = _as_mapping(report)
    document = _normalize(payload, repo)
    directory = resolve_out_dir(out_dir)
    markdown_path, json_path = _unique_paths(directory, str(document["date"]))
    root = _repo_root()

    def _display(path: Path) -> str:
        # 优先相对当前工作目录（生产进程的工作目录通常是仓库根或 backend/），
        # 调用方拿到返回值即可 ``open()``；两处都不匹配时退回绝对路径。
        candidates = [Path.cwd(), root]
        resolved = path.resolve()
        for base in candidates:
            try:
                return resolved.relative_to(base.resolve()).as_posix()
            except ValueError:
                continue
        return path.as_posix()

    markdown_path.write_text(render_markdown(document), encoding="utf-8")
    document["markdown_path"] = _display(markdown_path)
    document["json_path"] = _display(json_path)
    # 文件路径随 timing_json 落库，``GET /admin/sync/report/{id}`` 据此回读 JSON 全文。
    timing_block = document.setdefault("timing", {})
    # 键始终存在（None 表示调用方未提供），便于回读端点与前端做稳定判断。
    timing_block.setdefault("sync_history_id", None)
    timing_block["markdown_path"] = document["markdown_path"]
    timing_block["json_path"] = document["json_path"]
    json_path.write_text(json.dumps(document, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")

    row = publish_service.record_report(
        db,
        repository=str(document.get("repository")),
        base_commit=document.get("base_commit"),
        head_commit=document.get("head_commit"),
        counts=_as_mapping(document.get("counts")),
        distill=_as_mapping(document.get("distill")),
        timing=_as_mapping(document.get("timing")),
        exceptions=document.get("exceptions") or None,
        impact=_as_mapping(document.get("impact")),
    )
    db.flush()
    return {
        "history_id": int(row.id),
        "sync_history_id": _as_mapping(document.get("timing")).get("sync_history_id"),
        "report_no": str(row.report_no),
        "markdown_path": document["markdown_path"],
        "json_path": document["json_path"],
        "document": document,
    }


def report_payload(row: UpdateReport) -> dict[str, Any]:
    """Serialize one ``update_reports`` row into the report JSON contract.

    Args:
        row: Persisted report row.

    Returns:
        Report dict with the stored JSON blocks expanded.
    """
    timing = _as_mapping(row.timing_json)
    return {
        "id": int(row.id),
        "report_no": str(row.report_no),
        "sync_history_id": timing.get("sync_history_id"),
        "markdown_path": timing.get("markdown_path"),
        "json_path": timing.get("json_path"),
        "repository": str(row.repository),
        "base_commit": row.base_commit,
        "head_commit": row.head_commit,
        "counts": _as_mapping(row.counts_json),
        "distill": _as_mapping(row.distill_json),
        "timing": _as_mapping(row.timing_json),
        "exceptions": row.exceptions_json or [],
        "impact": _as_mapping(row.impact_json),
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def get_report(db: Session, history_id: int) -> dict[str, Any]:
    """Return the stored report for a ``sync_history`` id.

    ``update_reports`` has no dedicated link column, so the sync history id is kept
    inside ``timing_json["sync_history_id"]`` (JSON fallback rather than a new
    migration). When no row carries that id, the ``update_reports`` primary key is
    tried as a fallback so the endpoint stays usable with a report id as well.

    Args:
        db: Active session.
        history_id: ``sync_history`` id (or ``update_reports`` id as fallback).

    Returns:
        Report payload plus its ``document`` when the JSON artefact still exists.

    Raises:
        NotFoundError: when neither lookup matches.
    """
    rows = db.scalars(select(UpdateReport).order_by(UpdateReport.id.desc()).limit(500)).all()
    for row in rows:
        timing = _as_mapping(row.timing_json)
        if timing.get("sync_history_id") == int(history_id):
            return _with_document(report_payload(row))
    row = db.get(UpdateReport, int(history_id))
    if row is None:
        raise NotFoundError(f"sync report {history_id} not found")
    return _with_document(report_payload(row))


def _with_document(payload: dict[str, Any]) -> dict[str, Any]:
    """Attach the on-disk JSON document to a report payload when still present."""
    path = payload.get("timing", {}).get("json_path")
    if not path:
        return payload
    candidate = Path(str(path))
    if not candidate.is_absolute():
        # 落库的路径可能相对工作目录，也可能相对仓库根，按顺序取首个存在的。
        for base in (Path.cwd(), _repo_root()):
            resolved = base / candidate
            if resolved.exists():
                candidate = resolved
                break
    if candidate.exists():
        try:
            payload["document"] = json.loads(candidate.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):  # pragma: no cover - 文件被外部改动
            payload["document"] = None
    return payload


def distill_stats(db: Session, question_ids: Sequence[int] | None = None) -> dict[str, int]:
    """Count distillation outcomes live from ``distill_tasks``.

    The sync report is generated right after the import, before any model call
    has run, so its distill block would always read zero. This counts the tasks
    of the affected questions on demand so a refreshed report tells the truth.

    Args:
        db: Active session.
        question_ids: Question ids of the affected questions; ``None`` counts
            every task.

    Returns:
        ``{"success", "failed", "review_required", "pending", "running", "total"}``.
    """
    stmt = select(DistillTask.status, func.count(DistillTask.id)).group_by(DistillTask.status)
    ids = [int(item) for item in (question_ids or []) if item is not None]
    if ids:
        stmt = stmt.where(DistillTask.question_id.in_(ids))
    counts = {"success": 0, "failed": 0, "review_required": 0, "pending": 0, "running": 0}
    total = 0
    for status, amount in db.execute(stmt):
        key = str(status or "")
        total += int(amount)
        counts[key] = counts.get(key, 0) + int(amount)
    counts["total"] = total
    return counts


def refresh_report(
    db: Session,
    history_id: int,
    *,
    distill: Mapping[str, Any] | None = None,
    consistency: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Regenerate a report's artefacts and row with end-of-run statistics.

    The Markdown/JSON pair written at import time is overwritten in place (same
    paths, same ``update_reports`` row), so a run keeps exactly one report.

    Args:
        db: Active session; the caller owns commit/rollback.
        history_id: ``sync_history`` id (or ``update_reports`` id as fallback).
        distill: Distill block; defaults to :func:`distill_stats` for the
            affected question ids when the stored impact block names them.
        consistency: Consistency block to persist in the document.

    Returns:
        Updated report payload (see :func:`report_payload`).

    Raises:
        NotFoundError: when no report row matches ``history_id``.
    """
    rows = db.scalars(select(UpdateReport).order_by(UpdateReport.id.desc()).limit(500)).all()
    row = next(
        (
            item
            for item in rows
            if _as_mapping(item.timing_json).get("sync_history_id") == int(history_id)
        ),
        None,
    )
    if row is None:
        row = db.get(UpdateReport, int(history_id))
    if row is None:
        raise NotFoundError(f"sync report {history_id} not found")

    timing = dict(_as_mapping(row.timing_json))
    payload = report_payload(row)
    document = _as_mapping(payload.get("document")) or {
        "date": (row.created_at.date().isoformat() if row.created_at else datetime.now().date().isoformat()),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "repository": str(row.repository),
        "branch": "main",
        "base_commit": row.base_commit,
        "head_commit": row.head_commit,
        "counts": _as_mapping(row.counts_json),
        "impact": _as_mapping(row.impact_json),
        "exceptions": row.exceptions_json or [],
        "timing": timing,
    }
    question_ids = _as_mapping(row.impact_json).get("question_ids") or []
    document["distill"] = dict(distill) if distill is not None else distill_stats(db, question_ids)
    if consistency is not None:
        document["consistency"] = dict(consistency)
    document["generated_at"] = datetime.now().isoformat(timespec="seconds")

    markdown_path = Path(str(timing.get("markdown_path") or "")).expanduser()
    json_path = Path(str(timing.get("json_path") or "")).expanduser()
    if str(markdown_path):
        markdown_path.parent.mkdir(parents=True, exist_ok=True)
        markdown_path.write_text(render_markdown(document), encoding="utf-8")
    if str(json_path):
        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_text(
            json.dumps(document, ensure_ascii=False, indent=2, default=str) + "\n",
            encoding="utf-8",
        )

    row.distill_json = _as_mapping(document.get("distill"))
    timing["refreshed_at"] = document["generated_at"]
    row.timing_json = timing
    db.flush()
    return _with_document(report_payload(row))
