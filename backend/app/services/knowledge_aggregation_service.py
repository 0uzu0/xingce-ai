"""Knowledge aggregation, impact analysis and card-version review services.

The module is deliberately tolerant of the optional schema introduced by the
task-05 migration: callers can use it before or after migration 0004 is
applied. Optional columns/tables are discovered through SQLAlchemy inspect and
are only populated when they actually exist.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Iterable, Mapping, Sequence

from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from app.models import (
    DistillTask,
    KnowledgeCard,
    KnowledgeCardVersion,
    KnowledgePoint,
    KnowledgeRelation,
    KnowledgeSubject,
    Question,
    QuestionKnowledge,
    QuestionVersion,
)

# Exact Chinese keys emitted by the current distillation prompt plus common
# English aliases. Aliases are only used for field extraction; knowledge-point
# names themselves are never merged across different subjects.
_FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "point": ("考点定位", "知识点", "考点", "knowledge_point", "knowledge_points", "points"),
    "question_model": ("题目模型", "question_model", "problem_model"),
    "key_features": ("关键特征", "key_features", "features"),
    "reasoning": ("推理链", "推理过程", "reasoning_chain", "reasoning"),
    "official_solution": ("官方解法", "official_solution", "official"),
    "quick_solution": ("快速解法", "quick_solution", "shortcut"),
    "mistakes": ("易错点", "mistakes", "common_mistakes"),
    "mother_question": ("母题抽象", "mother_question", "archetype"),
    "boundaries": ("适用边界", "boundaries", "applicability"),
    "relations": ("关联知识", "related_knowledge", "relations"),
}
_CONTENT_ORDER = (
    "question_model",
    "key_features",
    "reasoning",
    "official_solution",
    "quick_solution",
    "mistakes",
    "mother_question",
    "boundaries",
)
_ARCHIVE_REASON = "replaced by source_hash "
_VERSION_STATUS_PENDING = "pending_review"
_VERSION_STATUS_APPROVED = "approved"
_VERSION_STATUS_REJECTED = "rejected"

# The ten-section distillation contract of the task-05 requirement document.
# The order is contractual: it is the order the prompt asks the model to answer
# in and the order review output renders the sections in.
_DISTILL_SECTIONS: tuple[str, ...] = (
    "point",
    "question_model",
    "key_features",
    "reasoning",
    "official_solution",
    "quick_solution",
    "mistakes",
    "mother_question",
    "boundaries",
    "relations",
)
_DISTILL_SECTION_LABELS: dict[str, str] = {
    "point": "考点定位",
    "question_model": "题目模型",
    "key_features": "关键特征",
    "reasoning": "推理链",
    "official_solution": "官方解法",
    "quick_solution": "快速解法",
    "mistakes": "易错点",
    "mother_question": "母题抽象",
    "boundaries": "适用边界",
    "relations": "关联知识",
}
# Payload fields through which a model may declare "do not auto-approve this".
_REVIEW_FLAG_FIELDS: tuple[str, ...] = (
    "review_flags",
    "review_required",
    "needs_review",
    "uncertainty",
    "uncertainties",
)
# Text markers meaning "the analysis itself is doubted".
_SUSPECT_ANALYSIS_MARKERS: tuple[str, ...] = (
    "解析疑似有误",
    "疑似有误",
    "解析存疑",
    "答案存疑",
    "需人工复核",
    "需要人工复核",
)
# Markers that a stem references an image the corpus may not have imported.
_IMAGE_REFERENCE_MARKERS: tuple[str, ...] = ("![", "<img", "【图", "[图片]")
_POINT_CODE_WIDTH = 3
_FALSY_FLAG_TEXT = {"", "0", "false", "none", "null", "no", "ok", "无", "否"}


def _now():
    """Return a naive UTC timestamp suitable for existing DateTime columns."""
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).replace(tzinfo=None)


def _column_names(model: type[Any]) -> set[str]:
    """Return physical column names for a declarative model."""
    table = getattr(model, "__table__", None)
    return {column.name for column in table.columns} if table is not None else set()


def _has_column(model: type[Any], name: str) -> bool:
    """Check whether a model maps a column before assigning to it."""
    return name in _column_names(model)


def _set_attr(row: Any, name: str, value: Any) -> None:
    """Set a mapped attribute only when the current schema exposes it."""
    if hasattr(type(row), name):
        setattr(row, name, value)


def _json_loads(value: Any) -> Any:
    """Parse JSON text or return already-decoded data; invalid input becomes None."""
    if value is None:
        return None
    if isinstance(value, (dict, list)):
        return value
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (TypeError, ValueError):
            return None
    return None


def _json_dumps(value: Any) -> str:
    """Serialize data deterministically for canonical hash calculation."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _as_text(value: Any) -> str:
    """Render a distillation field as stable readable text."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, Mapping):
        parts: list[str] = []
        for key, item in value.items():
            rendered = _as_text(item)
            if rendered:
                parts.append(f"{key}: {rendered}")
        return "\n".join(parts)
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return "\n".join(part for part in (_as_text(item) for item in value) if part)
    return str(value).strip()


def _field(source: Mapping[str, Any], name: str) -> Any:
    """Fetch a field by any of its configured Chinese/English aliases."""
    for alias in _FIELD_ALIASES[name]:
        if alias in source:
            return source[alias]
    return None


def _normalize_name(value: str) -> str:
    """Normalize a knowledge-point name for exact same-subject matching only."""
    text = (value or "").strip().lower()
    text = re.sub(r"[\s\u3000]+", "", text)
    text = re.sub(r"[，,。．·、:：;；!！?？\-—_()（）\[\]【】<>《》'\"`]+", "", text)
    return text


def _point_names(value: Any) -> list[str]:
    """Extract individual point names from string/list/dict point定位 payloads."""
    if value is None:
        return []
    if isinstance(value, str):
        return [part.strip() for part in re.split(r"[、,，;；\n]+", value) if part.strip()]
    if isinstance(value, Mapping):
        candidates: list[Any] = []
        for key in ("name", "points", "knowledge_points", "考点", "知识点", "考点定位", "aliases", "别名"):
            if key in value:
                candidates.append(value[key])
        names: list[str] = []
        for candidate in candidates:
            names.extend(_point_names(candidate))
        return names
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        names = []
        for item in value:
            names.extend(_point_names(item))
        return names
    text = _as_text(value)
    return [text] if text else []


def _parse_point_specs(payload: Any) -> list[dict[str, Any]]:
    """Turn strings/lists/dicts into normalized point specs with optional subject/aliases."""
    specs: list[dict[str, Any]] = []

    def add(name: str, subject: str | None = None, aliases: Iterable[str] = ()) -> None:
        name = name.strip()
        if not name:
            return
        clean_aliases = tuple(alias.strip() for alias in aliases if alias and alias.strip())
        for existing in specs:
            if existing["name"] == name and (existing.get("subject") or None) == (subject or None):
                existing["aliases"] = tuple(existing["aliases"]) + tuple(
                    alias for alias in clean_aliases if alias not in existing["aliases"]
                )
                return
        specs.append({"name": name, "subject": subject, "aliases": clean_aliases})

    def visit(value: Any, inherited_subject: str | None = None) -> None:
        if value is None:
            return
        if isinstance(value, str):
            for name in _point_names(value):
                add(name, inherited_subject)
            return
        if isinstance(value, Mapping):
            aliases_source: Any = ()
            for key in ("aliases", "别名", "alias"):
                if key in value:
                    aliases_source = value[key]
                    break
            aliases = _point_names(aliases_source)
            point_value: Any = None
            for key in ("name", "考点", "知识点", "考点定位", "knowledge_point", "point"):
                if key in value:
                    point_value = value[key]
                    break
            if point_value is None:
                for key in ("points", "knowledge_points", "items"):
                    if key in value:
                        visit(value[key], inherited_subject)
                        return
            subject = inherited_subject
            for key in ("subject", "学科", "科目", "discipline"):
                if key in value and value[key]:
                    subject = _as_text(value[key]) or inherited_subject
                    break
            if point_value is None:
                for key, item in value.items():
                    if key not in {"subject", "学科", "科目", "discipline", "aliases", "别名", "alias"}:
                        visit(item, subject)
                return
            if isinstance(point_value, (Mapping, list, tuple, set)):
                visit(point_value, subject)
                return
            add(_as_text(point_value), subject, aliases)
            return
        if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
            for item in value:
                visit(item, inherited_subject)

    visit(payload)
    return specs


def _task_subject(task: DistillTask) -> str | None:
    """Extract a subject from the distill task input when available."""
    for payload in (_json_loads(getattr(task, "input_json", None)), _json_loads(getattr(task, "output_json", None))):
        if isinstance(payload, Mapping):
            for key in ("subject", "subject_name", "学科", "科目"):
                value = payload.get(key)
                if value:
                    text = _as_text(value)
                    if text:
                        return text
    return None


def _question_version_no(db: Session, task: DistillTask) -> int | None:
    """Resolve the task's explicit or linked question version number."""
    explicit = getattr(task, "question_version_no", None)
    if isinstance(explicit, int) and explicit > 0:
        return explicit
    version_id = getattr(task, "question_version_id", None)
    if version_id is None:
        return None
    version = db.get(QuestionVersion, version_id)
    return int(version.version_no) if version is not None else None


def _card_content(payload: Mapping[str, Any]) -> str:
    """Build the canonical card content from the distillation sections."""
    sections: list[str] = []
    for field in _CONTENT_ORDER:
        text = _as_text(_field(payload, field))
        if text:
            sections.append(text)
    if not sections:
        sections.append(_as_text(payload))
    return "\n\n".join(sections)


def _source_hash(
    qid: str | None,
    question_version_no: int | None,
    prompt_version: str | None,
    model_name: str | None,
    content: str,
) -> str:
    """Compute the SHA256 identity of one distilled card source."""
    canonical = _json_dumps(
        {
            "qid": qid or "",
            "question_version_no": question_version_no,
            "prompt_version": prompt_version or "",
            "model_name": model_name or "",
            "content": content,
        }
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _question_identity(db: Session, task: DistillTask) -> tuple[int | None, str | None]:
    """Resolve the database question id and stable qid for a task."""
    question_id = getattr(task, "question_id", None)
    question = db.get(Question, question_id) if question_id is not None else None
    qid = getattr(question, "qid", None) if question is not None else None
    if not qid:
        payload = _json_loads(getattr(task, "input_json", None))
        if isinstance(payload, Mapping):
            qid = _as_text(payload.get("qid")) or None
    return question_id, qid


def _find_point(db: Session, name: str, subject: str | None, aliases: Sequence[str]) -> KnowledgePoint | None:
    """Find a point by exact same-subject name or exact same-subject alias only."""
    normalized = _normalize_name(name)
    normalized_subject = (subject or None) or "通用"
    candidates = list(db.scalars(select(KnowledgePoint)))
    same_subject = [
        point
        for point in candidates
        if (_as_text(getattr(point, "subject", None)) or "通用") == normalized_subject
    ]
    for point in same_subject:
        if _normalize_name(_as_text(getattr(point, "name", ""))) == normalized:
            return point
    alias_values = {_normalize_name(alias) for alias in aliases}
    if not alias_values:
        return None
    for point in same_subject:
        stored_aliases = _json_loads(getattr(point, "aliases_json", None))
        if isinstance(stored_aliases, list) and any(
            _normalize_name(_as_text(alias)) in alias_values for alias in stored_aliases
        ):
            return point
    return None


def _create_point(db: Session, name: str, subject: str | None, aliases: Sequence[str]) -> KnowledgePoint:
    """Insert a new knowledge point, preserving optional aliases when supported."""
    values: dict[str, Any] = {"name": name}
    if _has_column(KnowledgePoint, "subject"):
        values["subject"] = subject or "通用"
    if _has_column(KnowledgePoint, "aliases_json"):
        values["aliases_json"] = list(dict.fromkeys(aliases))
    row = KnowledgePoint(**values)
    db.add(row)
    db.flush()
    return row


_RELATED_LABEL_RE = re.compile(r"^\s*(?:关联|相关)?(?:考点|知识点|知识|主题)?\s*[:：]\s*")
_RELATED_TRAIL_RE = re.compile(r"[\s。.；;，,、]+$")


def _clean_related_name(name: str) -> str:
    """Strip the label/punctuation LLMs wrap around a related-knowledge name.

    Real outputs look like ``关联考点：平均数与增长率、比重计算。``; without this
    cleanup the label and the full stop leak into the point name and the lookup
    (and therefore the relation) never resolves.
    """
    cleaned = _RELATED_LABEL_RE.sub("", name.strip())
    cleaned = _RELATED_TRAIL_RE.sub("", cleaned)
    return cleaned.replace("（", "(").replace("）", ")").strip()


def _extract_related_point_names(payload: Mapping[str, Any]) -> list[str]:
    """Extract related-knowledge names without treating them as primary points."""
    related = _field(payload, "relations")
    names: list[str] = []
    if isinstance(related, Mapping):
        for key in ("points", "knowledge_points", "考点", "知识点", "names", "关联知识"):
            if key in related:
                names.extend(_point_names(related[key]))
        if not names:
            for key, value in related.items():
                if key not in {"description", "说明", "reason", "关系"}:
                    names.extend(_point_names(value))
    else:
        names = _point_names(related)
    cleaned = [_clean_related_name(name) for name in names]
    return list(dict.fromkeys(name for name in cleaned if name))


def _ensure_question_knowledge(
    db: Session, question_id: int | None, point_id: int
) -> None:
    """Create the question-to-point link once for an existing question."""
    if question_id is None:
        return
    exists = db.scalar(
        select(QuestionKnowledge.id).where(
            QuestionKnowledge.question_id == question_id,
            QuestionKnowledge.point_id == point_id,
        )
    )
    if exists is not None:
        return
    db.add(QuestionKnowledge(question_id=question_id, point_id=point_id))
    db.flush()


def _ensure_relation(
    db: Session,
    question_id: int | None,
    point_id: int,
    related_name: str,
    subject: str | None,
    unresolved: list[str] | None = None,
) -> bool:
    """Link the question to an existing same-subject related point.

    Related knowledge is never turned into a brand-new knowledge point here:
    an unknown name is recorded in ``unresolved`` so a reviewer can link it
    instead of silently polluting the point taxonomy.
    """
    if question_id is None or not related_name.strip():
        return False
    related = _find_point(db, related_name, subject, ())
    if related is None:
        if unresolved is not None:
            unresolved.append(related_name.strip())
        return False
    duplicate = db.scalar(
        select(KnowledgeRelation.id).where(
            KnowledgeRelation.from_question_id == question_id,
            KnowledgeRelation.to_point_id == related.id,
            KnowledgeRelation.relation_type == "related",
        )
    )
    if duplicate is not None:
        return False
    db.add(
        KnowledgeRelation(
            from_question_id=question_id,
            to_point_id=related.id,
            relation_type="related",
        )
    )
    db.flush()
    return True


def _metadata(
    task: DistillTask,
    qid: str | None,
    question_version_no: int | None,
    prompt_version: str | None,
    model_name: str | None,
    source_hash: str,
    card_ids: Sequence[int],
) -> dict[str, Any]:
    """Build the provenance metadata shared by card versions and the card itself."""
    task_id = getattr(task, "id", None)
    metadata: dict[str, Any] = {
        "source_qids": [qid] if qid else [],
        "source_versions": [question_version_no] if question_version_no is not None else [],
        "prompt_version": prompt_version,
        "model_name": model_name,
        "review_status": "pending",
        "distill_task_id": task_id,
        "source_hash": source_hash,
        "knowledge_card_ids": list(card_ids),
    }
    if task_id is not None:
        metadata["source_task_ids"] = [task_id]
    return metadata


def _archive_previous_versions(db: Session, card_id: int, keep_version_id: int) -> None:
    """Archive older pending versions of a card; never physically delete them."""
    previous = list(
        db.scalars(
            select(KnowledgeCardVersion).where(
                KnowledgeCardVersion.card_id == card_id,
                KnowledgeCardVersion.id != keep_version_id,
                KnowledgeCardVersion.status == _VERSION_STATUS_PENDING,
            )
        )
    )
    for version in previous:
        _set_attr(version, "is_archived", True)
        _set_attr(version, "archived_at", _now())
        if hasattr(type(version), "archived_reason"):
            version.archived_reason = _ARCHIVE_REASON


def _create_pending_version(
    db: Session,
    card: KnowledgeCard,
    *,
    title: str,
    content: str,
    source_hash: str,
    metadata: Mapping[str, Any],
    change_summary: str,
) -> KnowledgeCardVersion:
    """Insert the pending review version that publishes later."""
    version_no = db.scalar(
        select(KnowledgeCardVersion.version_no)
        .where(KnowledgeCardVersion.card_id == card.id)
        .order_by(KnowledgeCardVersion.version_no.desc())
    )
    next_version = int(version_no or 0) + 1
    values: dict[str, Any] = {
        "card_id": card.id,
        "version_no": next_version,
        "title": title,
        "content": content,
        "status": _VERSION_STATUS_PENDING,
        "source_hash": source_hash,
        "metadata_json": dict(metadata),
        "change_summary": change_summary,
    }
    version = KnowledgeCardVersion(**values)
    db.add(version)
    db.flush()
    return version


def aggregate_task(db: Session, task: DistillTask) -> dict[str, Any]:
    """Aggregate one completed distillation task into points/cards/versions/links.

    Same-name points are merged only inside the same subject; aliases are exact
    and subject-local. A repeated ``source_hash`` is a no-op (idempotent).
    New card changes are stored as pending card versions and old pending
    versions are archived through ``ArchiveMixin`` instead of being deleted.

    Args:
        db: Active SQLAlchemy session. The caller owns commit/rollback.
        task: DistillTask whose ``output_json`` carries the standard JSON.

    Returns:
        ``{"point_ids": [...], "card_ids": [...], "relations_added": N,
        "skipped": bool}``.
    """
    payload = _json_loads(getattr(task, "output_json", None))
    if not isinstance(payload, Mapping) or not payload:
        return {"point_ids": [], "card_ids": [], "relations_added": 0, "skipped": True}

    question_id, qid = _question_identity(db, task)
    version_no = _question_version_no(db, task)
    task_id = getattr(task, "id", None)
    prompt_version = _as_text(getattr(task, "prompt_version_name", None)) or None
    model_name = _as_text(getattr(task, "model_name", None)) or None
    input_payload = _json_loads(getattr(task, "input_json", None))
    if isinstance(input_payload, Mapping):
        prompt_version = prompt_version or _as_text(input_payload.get("prompt_version")) or None
        model_name = model_name or _as_text(input_payload.get("model_name")) or None
    content = _card_content(payload)
    source_hash = _source_hash(qid, version_no, prompt_version, model_name, content)

    existing_version = db.scalar(
        select(KnowledgeCardVersion).where(KnowledgeCardVersion.source_hash == source_hash).limit(1)
    )
    if existing_version is not None:
        return {
            "point_ids": [],
            "card_ids": [int(existing_version.card_id)],
            "relations_added": 0,
            "skipped": True,
        }
    existing_card = db.scalar(
        select(KnowledgeCard).where(KnowledgeCard.source_hash == source_hash).limit(1)
    )
    if existing_card is not None:
        return {
            "point_ids": [int(existing_card.id)],
            "card_ids": [int(existing_card.id)],
            "relations_added": 0,
            "skipped": True,
        }

    subject = _task_subject(task)
    if not subject and question_id is not None:
        question = db.get(Question, question_id)
        if question is not None:
            subject = _as_text(getattr(question, "subject", None)) or None

    # The model may omit ``review_flags``; only the aggregation layer knows the
    # stored question's data gaps, so it completes the flag list here and writes
    # it back into the payload for auditability (payload content is untouched,
    # therefore ``source_hash`` stays stable).
    review_question = db.get(Question, question_id) if question_id is not None else None
    review_flags = ensure_review_flags(payload, question=review_question)
    if review_flags and isinstance(getattr(task, "output_json", None), str):
        task.output_json = json.dumps(payload, ensure_ascii=False)
    point_specs = _parse_point_specs(_field(payload, "point"))
    if not point_specs:
        # A valid distillation without explicit 考点定位 still produces a
        # subject-level fallback card so provenance is not silently lost.
        point_specs = [{"name": subject or "综合考点", "subject": subject, "aliases": ()}]

    point_ids: list[int] = []
    card_ids: list[int] = []
    relations_added = 0
    unresolved_related: list[str] = []
    resolved_points: list[tuple[KnowledgePoint, dict[str, Any]]] = []
    for spec in point_specs:
        spec_subject = spec.get("subject") or subject
        point = _find_point(db, spec["name"], spec_subject, spec.get("aliases", ()))
        if point is None:
            point = _create_point(db, spec["name"], spec_subject, spec.get("aliases", ()))
        point_ids.append(int(point.id))
        resolved_points.append((point, spec))

    metadata = _metadata(
        task, qid, version_no, prompt_version, model_name, source_hash, []
    )
    if review_flags:
        metadata["review_flags"] = list(review_flags)
    for point, spec in resolved_points:
        card = _create_pending_card(
            db,
            point=point,
            subject=spec.get("subject") or subject,
            qid=qid,
            question_version_no=version_no,
            prompt_version=prompt_version,
            model_name=model_name,
            source_hash=source_hash,
            content=content,
            metadata=metadata,
            task=task,
        )
        card_ids.append(int(card.id))
        _ensure_question_knowledge(db, question_id, int(point.id))
        for related_name in _extract_related_point_names(payload):
            if related_name.strip() == _as_text(getattr(point, "name", "")).strip():
                continue
            if _ensure_relation(
                db,
                question_id,
                int(point.id),
                related_name,
                spec.get("subject") or subject,
                unresolved_related,
            ):
                relations_added += 1

    metadata["knowledge_card_ids"] = card_ids
    if unresolved_related:
        metadata["unresolved_related_points"] = sorted(set(unresolved_related))
    for card_id in card_ids:
        card = db.get(KnowledgeCard, card_id)
        if card is not None and isinstance(card.metadata_json, dict):
            card.metadata_json["knowledge_card_ids"] = card_ids
    for version in db.scalars(
        select(KnowledgeCardVersion).where(KnowledgeCardVersion.card_id.in_(card_ids))
    ):
        if isinstance(version.metadata_json, dict):
            version.metadata_json["knowledge_card_ids"] = card_ids

    return {
        "point_ids": point_ids,
        "card_ids": card_ids,
        "relations_added": relations_added,
        "skipped": False,
    }


def _create_pending_card(
    db: Session,
    *,
    point: KnowledgePoint,
    subject: str | None,
    qid: str | None,
    question_version_no: int | None,
    prompt_version: str | None,
    model_name: str | None,
    source_hash: str,
    content: str,
    metadata: Mapping[str, Any],
    task: DistillTask,
) -> KnowledgeCard:
    """Insert the formal card shell and its pending version, with provenance."""
    values: dict[str, Any] = {
        "point_id": point.id,
        "title": _as_text(getattr(point, "name", ""))[:255],
        "content": content,
        "status": "pending_review",
        "source_hash": source_hash,
        "metadata_json": dict(metadata),
    }
    if _has_column(KnowledgeCard, "standard_point_id"):
        # The column stores the standard point *code* (``数量关系.KP001``), not
        # the Chinese point name; see ``standard_point_code`` for the rules.
        values["standard_point_id"] = standard_point_code(db, subject=subject, point=point)
    if _has_column(KnowledgeCard, "subject") and subject:
        values["subject"] = subject
    if _has_column(KnowledgeCard, "source_qids_json"):
        values["source_qids_json"] = [qid] if qid else []
    if _has_column(KnowledgeCard, "source_versions_json"):
        values["source_versions_json"] = (
            [question_version_no] if question_version_no is not None else []
        )
    if _has_column(KnowledgeCard, "prompt_version"):
        values["prompt_version"] = prompt_version
    if _has_column(KnowledgeCard, "model_name"):
        values["model_name"] = model_name
    if _has_column(KnowledgeCard, "review_status"):
        values["review_status"] = "pending"
    card = KnowledgeCard(**values)
    db.add(card)
    db.flush()

    version = _create_pending_version(
        db,
        card,
        title=values["title"],
        content=content,
        source_hash=source_hash,
        metadata=metadata,
        change_summary=f"distill task {getattr(task, 'id', None)}",
    )
    _archive_previous_versions(db, int(card.id), int(version.id))
    return card


def analyze_impact(db: Session, changed_question_ids: list[int]) -> dict[str, Any]:
    """Report the knowledge graph affected by changed question ids.

    Only question links belonging to the supplied ids are traversed; unrelated
    points, cards and relations are never included.

    Args:
        db: Active SQLAlchemy session.
        changed_question_ids: Question primary keys whose content changed.

    Returns:
        A dict with ``question_id``/``qid``/``point_ids``/``card_ids``/
        ``relation_ids`` rows plus ``rebuild_required`` and aggregate IDs.
    """
    ids = list(dict.fromkeys(int(item) for item in changed_question_ids if item is not None))
    items: list[dict[str, Any]] = []
    all_point_ids: list[int] = []
    all_card_ids: list[int] = []
    all_relation_ids: list[int] = []
    all_qids: list[str] = []
    for question_id in ids:
        links = list(
            db.scalars(
                select(QuestionKnowledge).where(QuestionKnowledge.question_id == question_id)
            )
        )
        point_ids = list(dict.fromkeys(int(link.point_id) for link in links if link.point_id))
        card_ids: list[int] = []
        if point_ids:
            card_ids = list(
                db.scalars(
                    select(KnowledgeCard.id).where(KnowledgeCard.point_id.in_(point_ids))
                )
            )
            card_ids = list(dict.fromkeys(int(item) for item in card_ids))
        relation_ids: list[int] = []
        if question_id is not None:
            relation_ids = list(
                db.scalars(
                    select(KnowledgeRelation.id).where(
                        KnowledgeRelation.from_question_id == question_id
                    )
                )
            )
            relation_ids = list(dict.fromkeys(int(item) for item in relation_ids))
        question = db.get(Question, question_id)
        qid = getattr(question, "qid", None) if question is not None else None
        if qid:
            all_qids.append(_as_text(qid))
        items.append(
            {
                "question_id": question_id,
                "qid": qid,
                "point_ids": point_ids,
                "card_ids": card_ids,
                "relation_ids": relation_ids,
            }
        )
        all_point_ids.extend(point_ids)
        all_card_ids.extend(card_ids)
        all_relation_ids.extend(relation_ids)
    return {
        "changed_question_ids": ids,
        # ``question_ids``/``qids``/``affected_question_count`` are the fields the
        # publish flow and the sync report consume; ``changed_question_ids`` is
        # kept for backward compatibility.
        "question_ids": list(ids),
        "qids": list(dict.fromkeys(all_qids)),
        "affected_question_count": len(ids),
        "items": items,
        "point_ids": list(dict.fromkeys(all_point_ids)),
        "card_ids": list(dict.fromkeys(all_card_ids)),
        "relation_ids": list(dict.fromkeys(all_relation_ids)),
        "rebuild_required": bool(ids),
    }


def impact_report(db: Session, changed_question_ids: list[int]) -> dict[str, Any]:
    """``analyze_impact`` plus a human-readable Markdown impact report.

    The report is generated from the same traversal as the JSON payload, so the
    numbers in the document and the ids in the response can never disagree.

    Args:
        db: Active SQLAlchemy session.
        changed_question_ids: Question primary keys whose content changed.

    Returns:
        The ``analyze_impact`` dict with an extra ``markdown`` field.
    """
    impact = analyze_impact(db, changed_question_ids)
    lines = [
        "# 知识变更影响分析报告",
        "",
        f"- 受影响题目数：{impact['affected_question_count']}",
        f"- 受影响考点数：{len(impact['point_ids'])}",
        f"- 受影响知识卡数：{len(impact['card_ids'])}",
        f"- 受影响知识关联数：{len(impact['relation_ids'])}",
        f"- 需要重建检索索引：{'是' if impact['rebuild_required'] else '否'}",
        "",
        "| 题目 | 考点 | 知识卡 | 关联 |",
        "| --- | --- | --- | --- |",
    ]
    for item in impact["items"]:
        lines.append(
            "| {qid} | {points} | {cards} | {relations} |".format(
                qid=item.get("qid") or item.get("question_id"),
                points=", ".join(str(v) for v in item["point_ids"]) or "-",
                cards=", ".join(str(v) for v in item["card_ids"]) or "-",
                relations=", ".join(str(v) for v in item["relation_ids"]) or "-",
            )
        )
    impact["markdown"] = "\n".join(lines)
    return impact


def review_card_version(
    db: Session, version_id: int, approved: bool, reviewer: str
) -> dict[str, Any]:
    """Approve or reject one pending knowledge-card version.

    Approval is a review status only; it never writes card content. Publishing
    is performed by ``publish_service.publish_batch``.

    Args:
        db: Active SQLAlchemy session.
        version_id: KnowledgeCardVersion primary key.
        approved: True to approve, False to reject.
        reviewer: Reviewer identity for the audit metadata.

    Returns:
        ``{"version_id", "card_id", "status", "reviewed_by", "approved"}``.

    Raises:
        NotFoundError: when the version does not exist.
    """
    from app.errors import NotFoundError

    version = db.get(KnowledgeCardVersion, version_id)
    if version is None:
        raise NotFoundError(f"knowledge card version {version_id} not found")
    status = _VERSION_STATUS_APPROVED if approved else _VERSION_STATUS_REJECTED
    version.status = status
    metadata = version.metadata_json if isinstance(version.metadata_json, dict) else {}
    metadata["review_status"] = status
    metadata["reviewed_by"] = reviewer
    metadata["reviewed_at"] = _now().isoformat()
    version.metadata_json = metadata
    card = db.get(KnowledgeCard, version.card_id)
    if card is not None:
        if _has_column(KnowledgeCard, "review_status"):
            setattr(card, "review_status", status)
        if isinstance(card.metadata_json, dict):
            card.metadata_json["review_status"] = status
            card.metadata_json["reviewed_by"] = reviewer
    db.flush()
    return {
        "version_id": int(version.id),
        "card_id": int(version.card_id),
        "status": status,
        "reviewed_by": reviewer,
        "approved": approved,
    }


def _flag_label(value: Any) -> str:
    """Render a single review-flag value as a short auditable label."""
    text = _as_text(value)
    return text[:160]


def _payload_review_flags(payload: Mapping[str, Any]) -> list[str]:
    """Collect review flags declared by the model output itself."""
    flags: list[str] = []
    for field in _REVIEW_FLAG_FIELDS:
        if field not in payload:
            continue
        value = payload[field]
        if value is None or value is False:
            continue
        if value is True:
            flags.append(field)
            continue
        if isinstance(value, str):
            text = value.strip()
            if text.lower() in _FALSY_FLAG_TEXT:
                continue
            flags.append(_flag_label(text))
            continue
        if isinstance(value, Mapping):
            for key, item in value.items():
                if item is None or item is False:
                    continue
                rendered = _as_text(item)
                if rendered.lower() in _FALSY_FLAG_TEXT:
                    continue
                flags.append(f"{field}:{key}")
            continue
        if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
            for item in value:
                if item is None or item is False:
                    continue
                if isinstance(item, str) and item.strip().lower() in _FALSY_FLAG_TEXT:
                    continue
                flags.append(_flag_label(item) or field)
            continue
        flags.append(field)
    return [flag for flag in dict.fromkeys(flags) if flag]


def _question_review_flags(question: Any | None) -> list[str]:
    """Derive review flags from stored question data (missing answer/image)."""
    if question is None:
        return []
    flags: list[str] = []
    if not _as_text(getattr(question, "answer", None)):
        flags.append("missing_answer")
    try:
        images = getattr(question, "images", None)
        has_images = bool(images)
    except Exception:  # pragma: no cover - detached instances are not harmful
        has_images = True
    stem = _as_text(getattr(question, "stem", None))
    if not has_images and any(marker in stem for marker in _IMAGE_REFERENCE_MARKERS):
        flags.append("missing_image")
    return flags


def _suspect_analysis_flags(payload: Mapping[str, Any]) -> list[str]:
    """Detect self-doubted analysis text inside the solution sections.

    A model occasionally writes the analysis but marks it as wrong or in need of
    human confirmation (``解析疑似有误``/``答案存疑``...). Such a payload must never
    be auto-approved even when all ten sections are filled, so every section that
    carries the analysis is scanned for :data:`_SUSPECT_ANALYSIS_MARKERS`.

    Args:
        payload: Decoded model JSON output (read-only).

    Returns:
        Deduplicated ``suspected_analysis:<marker>`` flags; empty means clean.
    """
    flags: list[str] = []
    for field in ("reasoning", "official_solution", "quick_solution", "mistakes"):
        text = _as_text(_field(payload, field))
        if not text:
            continue
        for marker in _SUSPECT_ANALYSIS_MARKERS:
            if marker in text:
                flags.append(f"suspected_analysis:{marker}")
    return [flag for flag in dict.fromkeys(flags) if flag]


def ensure_review_flags(
    payload: dict[str, Any], *, question: Any | None = None
) -> list[str]:
    """Complete the review-flag list of a distillation payload in place.

    The model output normally carries ``review_flags`` (or ``uncertainty`` /
    ``needs_review``). When it does not, the aggregation layer is the only layer
    that knows whether the stored question misses an answer or an image, so it
    writes the merged list back into ``payload["review_flags"]``. Both the
    worker decision and the review queue then observe the same flags.

    Args:
        payload: Decoded model JSON output; mutated in place.
        question: Optional ``Question`` row used for completeness checks.

    Returns:
        The deduplicated combined flag list (empty list means "clean").
    """
    if not isinstance(payload, dict):
        return _payload_review_flags(payload)
    combined = list(_payload_review_flags(payload))
    combined.extend(_suspect_analysis_flags(payload))
    combined.extend(_question_review_flags(question))
    flags = [flag for flag in dict.fromkeys(combined) if flag]
    payload["review_flags"] = flags
    return flags


def evaluate_distillation(
    payload: Mapping[str, Any] | None,
    *,
    question: Any | None = None,
) -> dict[str, Any]:
    """Validate a distillation payload against the ten-section contract.

    This is the single decision point behind ``success`` vs ``review_required``:
    ``distill_worker`` never marks a task successful unless this function returns
    ``ok``. A payload is acceptable only when all ten sections are non-empty and
    no review flag fired; flags come from the payload itself
    (``review_flags``/``review_required``/``needs_review``/``uncertainty``) plus
    the question-level gaps appended by :func:`ensure_review_flags`.

    Args:
        payload: Decoded model JSON output.
        question: Optional ``Question`` row for data-completeness checks.

    Returns:
        ``{"ok", "section_count", "missing_sections", "flags", "reasons"}``.
    """
    if not isinstance(payload, Mapping):
        return {
            "ok": False,
            "section_count": 0,
            "missing_sections": list(_DISTILL_SECTION_LABELS.values()),
            "flags": [],
            "reasons": ["payload is not a JSON object"],
        }
    missing: list[str] = []
    section_count = 0
    for name in _DISTILL_SECTIONS:
        if _as_text(_field(payload, name)):
            section_count += 1
        else:
            missing.append(_DISTILL_SECTION_LABELS[name])
    flags = list(_payload_review_flags(payload))
    flags.extend(_suspect_analysis_flags(payload))
    flags.extend(_question_review_flags(question))
    flags = [flag for flag in dict.fromkeys(flags) if flag]
    reasons: list[str] = []
    if missing:
        reasons.append("missing sections: " + "/".join(missing))
    if flags:
        reasons.append("review flags: " + "/".join(flags))
    return {
        "ok": not missing and not flags,
        "section_count": section_count,
        "missing_sections": missing,
        "flags": flags,
        "reasons": reasons,
    }


def _sanitize_code_part(value: str) -> str:
    """Normalize one code segment: drop whitespace, replace the separator."""
    text = re.sub(r"[\s\u3000]+", "", _as_text(value))
    return text.replace(".", "_")[:64]


def _point_sequence_code(db: Session, point: KnowledgePoint) -> str:
    """Build ``KP001``-style stable sequence codes inside one subject."""
    subject_name = _as_text(getattr(point, "subject", None))
    stmt = select(KnowledgePoint.id).order_by(KnowledgePoint.id)
    if subject_name:
        stmt = stmt.where(KnowledgePoint.subject == subject_name)
    rank = 0
    for index, point_id in enumerate(db.scalars(stmt), start=1):
        if int(point_id) == int(point.id):
            rank = index
            break
    return f"KP{(rank or 1):0{_POINT_CODE_WIDTH}d}"


def standard_point_code(
    db: Session,
    *,
    subject: str | None,
    point: KnowledgePoint | None = None,
) -> str:
    """Return the stable standard code of a knowledge point.

    Encoding rules (contractual for downstream consumers):

    1. Subject segment: ``KnowledgeSubject.code`` when the subject can be
       resolved by code or name; otherwise the whitespace-stripped subject name;
       ``通用`` when neither is known.
    2. Point segment: a real point ``code`` column when the schema has one;
       otherwise a zero-padded sequence (``KP001``) derived from the point's
       ``id`` order inside its subject. The sequence is stable for a given
       database and never depends on the Chinese point name, so renaming a point
       does not change its code.

    Args:
        db: Active SQLAlchemy session.
        subject: Subject name or subject code reported by the caller.
        point: The knowledge point row whose code is requested.

    Returns:
        ``"<subject>.<point>"`` truncated to the ``standard_point_id`` width.
    """
    subject_text = _as_text(subject)
    subject_part = ""
    if subject_text:
        row = db.scalar(
            select(KnowledgeSubject).where(KnowledgeSubject.code == subject_text).limit(1)
        )
        if row is None:
            row = db.scalar(
                select(KnowledgeSubject).where(KnowledgeSubject.name == subject_text).limit(1)
            )
        if row is not None:
            subject_part = _sanitize_code_part(
                getattr(row, "code", None) or getattr(row, "name", None) or subject_text
            )
        subject_part = subject_part or _sanitize_code_part(subject_text)
    subject_part = subject_part or "通用"

    point_part = ""
    if point is not None:
        point_part = _sanitize_code_part(getattr(point, "code", None) or "")
        point_part = point_part or _point_sequence_code(db, point)
    return f"{subject_part}.{point_part}"[:128] if point_part else subject_part[:128]


def _first_text(value: Any) -> str | None:
    """Return the first non-empty text of a scalar or sequence value."""
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        for item in value:
            text = _as_text(item)
            if text:
                return text
        return None
    text = _as_text(value)
    return text or None


def _card_version_payload(
    db: Session, version: KnowledgeCardVersion, card: KnowledgeCard
) -> dict[str, Any]:
    """Render one card version in the admin review-queue shape."""
    metadata = version.metadata_json if isinstance(version.metadata_json, dict) else {}
    card_metadata = card.metadata_json if isinstance(card.metadata_json, dict) else {}
    point_name = None
    point_id = getattr(card, "point_id", None)
    if point_id is not None:
        point = db.get(KnowledgePoint, int(point_id))
        point_name = _as_text(getattr(point, "name", None)) or None
    created = getattr(version, "created_at", None)
    content = _as_text(getattr(version, "content", None))
    flags = metadata.get("review_flags") or card_metadata.get("review_flags") or []
    return {
        "version_id": int(getattr(version, "id", 0) or 0),
        "card_id": int(getattr(card, "id", 0) or 0),
        "point_name": point_name,
        "card_title": _as_text(getattr(version, "title", None))
        or _as_text(getattr(card, "title", None))
        or None,
        "version_no": int(getattr(version, "version_no", 1) or 1),
        "status": _as_text(getattr(version, "status", None)) or None,
        "source_qid": _first_text(getattr(card, "source_qids_json", None))
        or _first_text(metadata.get("source_qids")),
        "model": _as_text(getattr(card, "model_name", None))
        or _as_text(metadata.get("model_name"))
        or None,
        "prompt_version": _as_text(getattr(card, "prompt_version", None))
        or _as_text(metadata.get("prompt_version"))
        or None,
        "created_at": created.isoformat() if hasattr(created, "isoformat") else created,
        "content_preview": re.sub(r"\s+", " ", content)[:120],
        "review_flags": [flag for flag in flags if flag],
    }


def card_version_payload(db: Session, version_id: int) -> dict[str, Any]:
    """Render one card version in the admin review-queue shape by primary key.

    Args:
        db: Active SQLAlchemy session.
        version_id: ``KnowledgeCardVersion`` primary key.

    Returns:
        The same dict shape as :func:`list_pending_cards` rows.

    Raises:
        NotFoundError: when the version does not exist.
    """
    from app.errors import NotFoundError

    version = db.get(KnowledgeCardVersion, version_id)
    if version is None:
        raise NotFoundError(f"knowledge card version {version_id} not found")
    card = db.get(KnowledgeCard, version.card_id)
    if card is None:
        raise NotFoundError(f"knowledge card {version.card_id} not found")
    return _card_version_payload(db, version, card)


def list_pending_cards(
    db: Session, *, limit: int = 50, status: str | None = "pending_review"
) -> list[dict[str, Any]]:
    """List knowledge-card versions waiting for human review.

    Args:
        db: Active SQLAlchemy session.
        limit: Page size, clamped to ``1..200``.
        status: Version status filter; ``all`` returns every card version.

    Returns:
        Review-queue rows as produced by :func:`_card_version_payload`, newest
        first.
    """
    size = max(1, min(int(limit or 50), 200))
    normalized = _as_text(status).lower() if status is not None else _VERSION_STATUS_PENDING
    if not normalized:
        normalized = _VERSION_STATUS_PENDING
    stmt = (
        select(KnowledgeCardVersion, KnowledgeCard)
        .join(KnowledgeCard, KnowledgeCard.id == KnowledgeCardVersion.card_id)
        .order_by(
            KnowledgeCardVersion.created_at.desc(),
            KnowledgeCardVersion.id.desc(),
        )
        .limit(size)
    )
    if normalized != "all":
        stmt = stmt.where(KnowledgeCardVersion.status == normalized)
    return [
        _card_version_payload(db, version, card) for version, card in db.execute(stmt)
    ]
