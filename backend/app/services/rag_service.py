"""Deterministic hybrid retrieval over the local corpus.

Keyword search uses SQLite FTS5/LIKE. The vector leg is an honestly named
deterministic character n-gram TF-IDF vector (``keyword_vector``): it is a local
text vector, not a learned embedding. External text is always treated as data.
"""
from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import KnowledgeCard, KnowledgeCardVersion, KnowledgePoint, Question, QuestionKnowledge, QuestionVersion

SOURCE_PRIORITY = {
    "current_question": 0,
    "knowledge_card": 1,
    "similar_question": 2,
    "related_point": 3,
    "extension": 4,
}


def _json_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    import json

    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError):
        return str(value)


def _tokens(text: str) -> list[str]:
    """Character bigrams plus ASCII words; locale-independent and deterministic."""
    value = re.sub(r"\s+", " ", (text or "").lower())
    words = re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]", value)
    grams = [value[i : i + 2] for i in range(len(value) - 1) if not value[i : i + 2].isspace()]
    return words + grams


def keyword_vector(text: str) -> dict[str, float]:
    """Local deterministic text vector (NOT a trained semantic embedding)."""
    counts = Counter(_tokens(text))
    if not counts:
        return {}
    norm = math.sqrt(sum(v * v for v in counts.values()))
    return {key: value / norm for key, value in counts.items()}


def _cosine(left: dict[str, float], right: dict[str, float]) -> float:
    if not left or not right:
        return 0.0
    if len(left) > len(right):
        left, right = right, left
    return sum(weight * right.get(key, 0.0) for key, weight in left.items())


def _fts_query(text: str) -> str | None:
    parts = re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z0-9]{2,}", text or "")
    if not parts:
        return None
    return " AND ".join('"' + part.replace('"', "") + '"' for part in parts[:8])


def _fts_hits(db: Session, table: str, query: str, limit: int = 50) -> dict[int, float]:
    expr = _fts_query(query)
    if not expr:
        return {}
    try:
        rows = db.execute(
            f"SELECT rowid, bm25({table}) AS score FROM {table} WHERE {table} MATCH ? LIMIT ?",
            (expr, limit),
        ).all()
    except Exception:
        return {}
    return {int(row[0]): float(-row[1]) for row in rows if row[1] is not None}


def _record(
    *,
    source_kind: str,
    content: str,
    qid: str | None = None,
    version: Any = None,
    card_version: Any = None,
    module: str | None = None,
    second_level: str | None = None,
    ref_id: int | None = None,
    score: float = 0.0,
    hybrid_score: float = 0.0,
    retrieval: str | None = None,
) -> dict[str, Any]:
    return {
        "source_kind": source_kind,
        "priority": SOURCE_PRIORITY.get(source_kind, 9),
        "content": content,
        "qid": qid,
        "version": version,
        "card_version": card_version,
        "module": module,
        "second_level": second_level,
        "ref_id": ref_id,
        "score": _round(score),
        "hybrid_score": _round(hybrid_score),
        "retrieval": retrieval or "deterministic-keyword-vector+metadata",
    }


def _round(value: float) -> float:
    return round(float(value), 4)


def retrieve(
    db: Session,
    query: str,
    *,
    qid: str | None = None,
    question_id: int | None = None,
    question_version_id: int | None = None,
    module: str | None = None,
    second_level: str | None = None,
    limit: int = 12,
) -> list[dict[str, Any]]:
    """Five-tier hybrid retrieval with metadata filters and explicit sources."""
    query = (query or "").strip()
    vector = keyword_vector(query)
    text = f"{query} {qid or ''}"
    question_hits = _fts_hits(db, "question_fts", text, max(50, limit * 4))
    card_hits = _fts_hits(db, "knowledge_fts", text, max(50, limit * 4))
    results: list[dict[str, Any]] = []

    # Tier 1 — the exact current question/version (never inferred from model text).
    question = None
    if question_id:
        question = db.get(Question, question_id)
    if question is None and qid:
        stmt = select(Question).where(Question.qid == qid)
        if module:
            stmt = stmt.where(Question.module == module)
        question = db.scalar(stmt.order_by(Question.id))
    if question is not None:
        version = None
        if question_version_id:
            version = db.get(QuestionVersion, question_version_id)
        if version is None:
            version = db.scalar(
                select(QuestionVersion)
                .where(QuestionVersion.question_id == question.id)
                .order_by(QuestionVersion.version_no.desc())
            )
        content = "\n".join(
            part
            for part in (
                f"题干：{question.stem}",
                f"选项：{_json_text(question.options_json)}",
                f"官方答案：{question.answer}",
                version.explanation_snapshot if version else question.explanation,
            )
            if part
        )
        results.append(
            _record(
                source_kind="current_question",
                content=content,
                qid=question.qid,
                version=version.version_no if version else None,
                module=question.module,
                second_level=question.second_level,
                ref_id=question.id,
                score=1.0,
                hybrid_score=1.0,
                retrieval="exact-match",
            )
        )

    # Tier 2 — knowledge cards, restricted to published versions.
    card_stmt = select(KnowledgeCard).where(KnowledgeCard.status == "published")
    if second_level or module:
        card_stmt = card_stmt.join(KnowledgePoint, KnowledgeCard.point_id == KnowledgePoint.id).where(
            (KnowledgePoint.name == (second_level or module))
            | (KnowledgePoint.subject == module)
        )
    cards = list(db.scalars(card_stmt.limit(max(20, limit * 2))))
    for card in cards:
        version = db.scalar(
            select(KnowledgeCardVersion)
            .where(
                KnowledgeCardVersion.card_id == card.id,
                KnowledgeCardVersion.status == "published",
            )
            .order_by(KnowledgeCardVersion.version_no.desc())
        )
        content = (version.content if version else card.content) or ""
        keyword = card_hits.get(card.id, 0.0)
        semantic = _cosine(vector, keyword_vector(f"{card.title} {content}"))
        score = 0.55 * keyword + 0.45 * semantic
        if query and score <= 0.02:
            continue
        results.append(
            _record(
                source_kind="knowledge_card",
                content=f"{card.title}\n{content}",
                card_version=version.version_no if version else getattr(card, "version", None),
                module=getattr(card.point, "subject", None) if card.point else None,
                second_level=getattr(card.point, "name", None) if card.point else None,
                ref_id=card.id,
                score=score,
                hybrid_score=score,
            )
        )

    # Tiers 3/4/5 — similar questions and related points via links/metadata.
    stmt = select(Question).where(Question.status == "active")
    if module:
        stmt = stmt.where(Question.module == module)
    if second_level:
        stmt = stmt.where(Question.second_level == second_level)
    if qid:
        stmt = stmt.where(Question.qid != qid)
    if question:
        linked_point_ids = list(
            db.scalars(select(QuestionKnowledge.point_id).where(QuestionKnowledge.question_id == question.id))
        )
        related_ids: list[int] = []
        if linked_point_ids:
            related_ids.extend(
                item
                for item in db.scalars(
                    select(QuestionKnowledge.question_id).where(
                        QuestionKnowledge.point_id.in_(linked_point_ids),
                        QuestionKnowledge.question_id != question.id,
                    )
                )
                if item
            )
        relation_model = getattr(__import__("app.models", fromlist=["KnowledgeRelation"]), "KnowledgeRelation", None)
        if relation_model is not None:
            try:
                related_ids.extend(
                    item
                    for item in db.scalars(
                        select(relation_model.from_question_id).where(
                            relation_model.from_question_id.is_not(None),
                            relation_model.from_question_id != question.id,
                        )
                    )
                    if item
                )
            except Exception:
                pass
        stmt = stmt.where(Question.id.in_(related_ids))
    candidates = list(db.scalars(stmt.order_by(Question.id).limit(max(30, limit * 3))))
    for item in candidates:
        candidate_text = f"{item.qid} {item.stem} {_json_text(item.options_json)}"
        keyword_score = question_hits.get(item.id, 0.0)
        vector_score = _cosine(vector, keyword_vector(candidate_text))
        score = 0.55 * keyword_score + 0.45 * vector_score
        if score <= 0 and not query:
            continue
        results.append(
            _record(
                source_kind="similar_question",
                content=f"题干：{item.stem}\n答案：{item.answer}\n解析：{item.explanation or ''}",
                qid=item.qid,
                version=getattr(item, "version", None),
                module=item.module,
                second_level=item.second_level,
                ref_id=item.id,
                score=score,
                hybrid_score=score,
            )
        )

    # Tier 4 — related knowledge points from explicit graph relations.
    if question is not None:
        point_stmt = (
            select(KnowledgePoint)
            .join(QuestionKnowledge, QuestionKnowledge.point_id == KnowledgePoint.id)
            .where(QuestionKnowledge.question_id == question.id)
        )
        for point in db.scalars(point_stmt.limit(8)):
            results.append(
                _record(
                    source_kind="related_point",
                    content=f"{point.name}：{point.description or ''}",
                    module=point.subject,
                    second_level=point.name,
                    ref_id=point.id,
                    score=0.3,
                    hybrid_score=0.3,
                )
            )

    # Tier 5 — extension: other local questions/cards matched by FTS or vector only.
    if vector:
        for item in list(db.scalars(select(Question).where(Question.status == "active").limit(max(20, limit * 2)))):
            if any(r.get("qid") == item.qid and r["source_kind"] == "similar_question" for r in results):
                continue
            text = f"{item.stem} {_json_text(item.options_json)}"
            score = 0.45 * question_hits.get(item.id, 0.0) + 0.55 * _cosine(vector, keyword_vector(text))
            if score > 0.05:
                results.append(
                    _record(
                        source_kind="extension",
                        content=text,
                        qid=item.qid,
                        module=item.module,
                        second_level=item.second_level,
                        ref_id=item.id,
                        score=score,
                        hybrid_score=score,
                    )
                )

    # Highest priority first; within a tier, best hybrid score first.
    results.sort(key=lambda item: (item["priority"], -item["hybrid_score"], item["qid"] or ""))
    seen: set[tuple[str, Any, str]] = set()
    unique: list[dict[str, Any]] = []
    for item in results:
        key = (item["source_kind"], item["ref_id"], item["qid"] or "")
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
        if len(unique) >= limit:
            break
    return unique


def hybrid_search(*args: Any, **kwargs: Any) -> list[dict[str, Any]]:
    return retrieve(*args, **kwargs)
