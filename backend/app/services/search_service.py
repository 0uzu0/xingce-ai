"""Full-text question and knowledge search over SQLite FTS5 with fallback."""
from __future__ import annotations

import logging
import re
import traceback
from typing import Any

from sqlalchemy import func, select, text

logger = logging.getLogger("xingce.search")
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.models import KnowledgeCard, Question, QuestionMaterial

_WORD_RE = re.compile(r"\w+", re.UNICODE)


def _tokenize(value: str) -> list[str]:
    return [t for t in _WORD_RE.findall(value.lower()) if t]


def _match_expr(query: str) -> str:
    # The FTS tables use the trigram tokenizer: a raw Chinese phrase must stay
    # one quoted phrase instead of being broken into \w+ tokens. Whitespace
    # separates independent phrases, combined with AND.
    parts = [part for part in re.split(r"\s+", query.strip()) if part]
    return " AND ".join('"' + part.replace('"', '""') + '"' for part in parts)


def _ensure_fts_conn(conn) -> None:
    """Create or repair the trigram FTS tables on an open connection."""
    for name in ("question_fts", "knowledge_fts"):
        definition = conn.execute(
            text("SELECT sql FROM sqlite_master WHERE type='table' AND name=:name"),
            {"name": name},
        ).scalar()
        if definition and "trigram" not in str(definition).lower():
            # Existing legacy indexes used unicode61 and cannot match
            # Chinese substrings; recreate with trigram tokenization.
            conn.execute(text(f"DROP TABLE {name}"))
    conn.execute(
        text(
            "CREATE VIRTUAL TABLE IF NOT EXISTS question_fts USING fts5("
            "qid, module, second_level, stem, options, answer, explanation, material, "
            "content='', tokenize='trigram')"
        )
    )
    conn.execute(
        text(
            "CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_fts USING fts5("
            "card_id UNINDEXED, title, content, content='', tokenize='trigram')"
        )
    )


def ensure_fts(target: Engine | Session) -> bool:
    """Create the FTS indexes, accepting either an Engine or an open Session.

    Passing the caller's Session is what makes this safe inside a write
    transaction: opening a second connection to the same SQLite file while the
    first one holds the write lock fails with "database is locked".
    """
    engine = target.get_bind() if isinstance(target, Session) else target
    if engine.dialect.name != "sqlite":
        return False
    try:
        if isinstance(target, Session):
            _ensure_fts_conn(target.connection())
        else:
            with target.begin() as conn:
                _ensure_fts_conn(conn)
        return True
    except Exception:
        return False


def _question_payload(question: Question, rank: float | None = None) -> dict[str, Any]:
    item = {
        "id": question.id,
        "qid": question.qid,
        "module": question.module,
        "second_level": question.second_level,
        "question_type": question.question_type,
        "stem": question.stem,
        "options": question.options_json,
        "answer": question.answer,
        "explanation": question.explanation,
        "source": question.source,
    }
    if rank is not None:
        item["rank"] = rank
    return item


def _table_exists(db: Session, name: str) -> bool:
    try:
        return bool(
            db.execute(
                text("SELECT 1 FROM sqlite_master WHERE type='table' AND name=:name"),
                {"name": name},
            ).scalar()
        )
    except Exception:
        return False


def rebuild_index(db: Session) -> dict[str, Any]:
    """Public alias used by operational scripts; rebuilds both FTS indexes."""
    return rebuild_fts(db)


def rebuild_fts(db: Session) -> dict[str, Any]:
    """Drop and recreate the FTS indexes, then refill them from source tables.

    Runs on the caller's connection on purpose. Publishing rebuilds the index
    inside its own transaction; opening a separate engine connection there
    made SQLite raise "database is locked" (DROP TABLE question_fts).
    """
    conn = db.connection()
    if not ensure_fts(db):
        return {"enabled": False, "question_fts": 0, "knowledge_fts": 0}
    # FTS5 contentless tables cannot be emptied with DELETE; recreate them.
    for name in ("question_fts", "knowledge_fts"):
        conn.execute(text(f"DROP TABLE IF EXISTS {name}"))
    _ensure_fts_conn(conn)
    rows = db.execute(
        select(
            Question.id,
            Question.qid,
            Question.module,
            Question.second_level,
            Question.stem,
            Question.options_json,
            Question.answer,
            Question.explanation,
            func.coalesce(func.group_concat(QuestionMaterial.content, " "), ""),
        )
        .outerjoin(QuestionMaterial, QuestionMaterial.question_id == Question.id)
        .group_by(Question.id)
    ).all()
    for row in rows:
        db.execute(
            text(
                "INSERT INTO question_fts(rowid,qid,module,second_level,stem,options,answer,explanation,material) "
                "VALUES (:id,:qid,:module,:second_level,:stem,:options,:answer,:explanation,:material)"
            ),
            {
                "id": row[0],
                "qid": row[1] or "",
                "module": row[2] or "",
                "second_level": row[3] or "",
                "stem": row[4] or "",
                "options": str(row[5] or ""),
                "answer": row[6] or "",
                "explanation": row[7] or "",
                "material": row[8] or "",
            },
        )
    cards = db.execute(select(KnowledgeCard.id, KnowledgeCard.title, KnowledgeCard.content)).all()
    for card in cards:
        db.execute(
            text("INSERT INTO knowledge_fts(card_id,title,content) VALUES (:id,:title,:content)"),
            {"id": card[0], "title": card[1] or "", "content": card[2] or ""},
        )
    db.commit()
    return {"enabled": True, "question_fts": len(rows), "knowledge_fts": len(cards)}


def _fts_enabled(db: Session) -> bool:
    """True only when the trigram virtual table is usable in this database."""
    try:
        definition = db.execute(
            text("SELECT sql FROM sqlite_master WHERE type='table' AND name='question_fts'")
        ).scalar()
        if not definition or "trigram" not in str(definition).lower():
            return False
        db.execute(
            text("SELECT rowid FROM question_fts WHERE question_fts MATCH :q LIMIT 0"),
            {"q": '"x"'},
        )
        return True
    except Exception:
        return False


def search_questions(db: Session, query: str, limit: int = 20, offset: int = 0) -> dict[str, Any]:
    query = (query or "").strip()
    if not query:
        rows = list(db.scalars(select(Question).order_by(Question.id).offset(offset).limit(limit)))
        return {
            "total": int(db.scalar(select(func.count()).select_from(Question)) or 0),
            "items": [_question_payload(q) for q in rows],
            "mode": "list",
        }
    if _fts_enabled(db) and len(query) >= 3:
        match = _match_expr(query)
        if match:
            try:
                count_sql = text("SELECT COUNT(*) FROM question_fts WHERE question_fts MATCH :q")
                params = {"q": match, "limit": min(max(1, limit), 200), "offset": max(0, offset)}
                # Contentless FTS5 tables return NULL for projected columns;
                # resolve rowids first, then load full ORM entities.
                rowids = [
                    int(row[0])
                    for row in db.execute(
                        text(
                            "SELECT rowid FROM question_fts WHERE question_fts MATCH :q "
                            "ORDER BY bm25(question_fts) LIMIT :limit OFFSET :offset"
                        ),
                        params,
                    ).all()
                ]
                total = db.execute(count_sql, params).scalar()
                by_id = {
                    q.id: q
                    for q in db.scalars(select(Question).where(Question.id.in_(rowids)))
                    if q.id is not None
                }
                rows = [by_id[i] for i in rowids if i in by_id]
                return {
                    "total": int(total or 0),
                    "items": [_question_payload(q) for q in rows],
                    "mode": "fts",
                }
            except Exception as exc:
                db.rollback()
                logger.warning(
                    "fts_query_failed",
                    extra={
                        "context": {
                            "query": query,
                            "error": str(exc),
                            "traceback": traceback.format_exc(),
                        }
                    },
                )
                # FTS is a performance optimisation; always degrade to LIKE.
    like = f"%{query}%"
    predicate = func.coalesce(Question.stem, "").like(like) | func.coalesce(
        Question.explanation, ""
    ).like(like) | func.coalesce(Question.qid, "").like(like)
    rows = list(
        db.scalars(
            select(Question)
            .where(predicate)
            .order_by(Question.id)
            .offset(offset)
            .limit(min(max(1, limit), 200))
        )
    )
    return {
        "total": int(db.scalar(select(func.count()).select_from(Question).where(predicate)) or 0),
        "items": [_question_payload(q) for q in rows],
        "mode": "like",
    }
