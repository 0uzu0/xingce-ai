"""Question repository and search service used by /questions and /search."""
from __future__ import annotations

import re
import sqlite3
from typing import Any

from sqlalchemy import and_, func, inspect, or_, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.models import ExamPaper, PaperQuestion, Question, QuestionVersion

_WORD_RE = re.compile(r"\w+", re.UNICODE)


def _tokenize(value: str) -> list[str]:
    return [t for t in _WORD_RE.findall(value.lower()) if t]


class QuestionRepository:
    def __init__(self, db: Session):
        self.db = db

    def get(self, question_id: int) -> Question | None:
        return self.db.get(Question, question_id)

    def paper_by_path(self, relative_path: str) -> ExamPaper | None:
        return self.db.scalar(select(ExamPaper).where(ExamPaper.source_sha == relative_path))

    def question_by_qid(self, qid: str) -> Question | None:
        return self.db.scalar(select(Question).where(Question.qid == qid))

    def question_version(self, question_id: int) -> QuestionVersion | None:
        return self.db.scalar(
            select(QuestionVersion)
            .where(QuestionVersion.question_id == question_id)
            .order_by(QuestionVersion.version_no.desc())
        )

    def counts(self) -> dict[str, int]:
        return {
            "questions": int(self.db.scalar(select(func.count()).select_from(Question)) or 0),
            "papers": int(self.db.scalar(select(func.count()).select_from(ExamPaper)) or 0),
            "occurrences": int(
                self.db.scalar(select(func.count()).select_from(PaperQuestion)) or 0
            ),
        }

    def list_questions(
        self,
        q: str | None = None,
        module: str | None = None,
        second_level: str | None = None,
        qid: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[Question], int]:
        stmt = select(Question).where(Question.status == "active")
        count_stmt = select(func.count()).select_from(Question).where(Question.status == "active")
        if module:
            stmt = stmt.where(Question.module == module)
            count_stmt = count_stmt.where(Question.module == module)
        if second_level:
            stmt = stmt.where(Question.second_level == second_level)
            count_stmt = count_stmt.where(Question.second_level == second_level)
        if qid:
            stmt = stmt.where(Question.qid.contains(qid))
            count_stmt = count_stmt.where(Question.qid.contains(qid))
        if q:
            like = f"%{q}%"
            predicate = or_(
                Question.stem.like(like),
                Question.explanation.like(like),
                Question.qid.like(like),
            )
            stmt = stmt.where(predicate)
            count_stmt = count_stmt.where(predicate)
        total = int(self.db.scalar(count_stmt) or 0)
        rows = list(
            self.db.scalars(
                stmt.order_by(Question.id).offset(max(0, offset)).limit(min(max(1, limit), 200))
            )
        )
        return rows, total

    def similar(self, question_id: int, limit: int = 10) -> list[Question]:
        question = self.db.get(Question, question_id)
        if question is None:
            return []
        stmt = select(Question).where(Question.id != question_id, Question.status == "active")
        if question.module:
            stmt = stmt.where(Question.module == question.module)
        return list(self.db.scalars(stmt.limit(limit)))


def _fts_sqlite_tokens(query: str) -> str:
    tokens = _tokenize(query)
    if not tokens:
        return ""
    return " OR ".join('"' + token.replace('"', '""') + '"' for token in tokens)


def ensure_fts(engine: Engine) -> bool:
    """Create SQLite FTS5 tables if the backend supports them. Returns success."""
    if engine.dialect.name != "sqlite":
        return False
    with engine.begin() as conn:
        try:
            conn.execute(
                text(
                    "CREATE VIRTUAL TABLE IF NOT EXISTS question_fts USING fts5("
                    "qid, module, second_level, stem, options, answer, explanation, material, "
                    "content='', tokenize='unicode61')"
                )
            )
            conn.execute(
                text(
                    "CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_fts USING fts5("
                    "card_id UNINDEXED, title, content, content='', tokenize='unicode61')"
                )
            )
        except Exception:
            return False
    return True


def _rebuild_question_fts(db: Session) -> int:
    db.execute(text("DELETE FROM question_fts"))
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
    )
    count = 0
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
        count += 1
    return count


def _rebuild_knowledge_fts(db: Session) -> int:
    from app.models import KnowledgeCard

    db.execute(text("DELETE FROM knowledge_fts"))
    rows = db.execute(select(KnowledgeCard.id, KnowledgeCard.title, KnowledgeCard.content))
    for row in rows:
        db.execute(
            text(
                "INSERT INTO knowledge_fts(card_id,title,content) VALUES (:id,:title,:content)"
            ),
            {"id": row[0], "title": row[1] or "", "content": row[2] or ""},
        )
    return int(len(rows.all()) if hasattr(rows, "all") else 0)


def rebuild_fts(db: Session) -> dict[str, int]:
    from app.database import engine

    if not engine.dialect.name == "sqlite":
        return {"question_fts": 0, "knowledge_fts": 0, "enabled": 0}
    if not ensure_fts(engine):
        return {"question_fts": 0, "knowledge_fts": 0, "enabled": 0}
    try:
        question_count = _rebuild_question_fts(db)
        knowledge_count = _rebuild_knowledge_fts(db)
        db.commit()
        return {
            "question_fts": question_count,
            "knowledge_fts": knowledge_count,
            "enabled": 1,
        }
    except Exception:
        db.rollback()
        raise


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


def search_questions(db: Session, query: str, limit: int = 20, offset: int = 0) -> dict[str, Any]:
    """FTS5 search with a LIKE fallback for short CJK queries/no FTS support."""
    query = (query or "").strip()
    if not query:
        rows, total = QuestionRepository(db).list_questions(limit=limit, offset=offset)
        return {
            "total": total,
            "items": [_question_payload(q) for q in rows],
            "mode": "list",
        }
    if _table_exists(db, "question_fts"):
        match = _fts_sqlite_tokens(query)
        if match:
            try:
                total_row = db.execute(
                    text("SELECT COUNT(*) FROM question_fts WHERE question_fts MATCH :q"),
                    {"q": match},
                ).scalar()
                rows = db.execute(
                    text(
                        "SELECT q.*, bm25(question_fts) AS rank FROM question_fts "
                        "JOIN questions q ON q.id=question_fts.rowid "
                        "WHERE question_fts MATCH :q ORDER BY rank LIMIT :limit OFFSET :offset"
                    ),
                    {"q": match, "limit": min(max(1, limit), 200), "offset": max(0, offset)},
                ).mappings().all()
                return {
                    "total": int(total_row or 0),
                    "items": [_question_payload(dict(row), rank=float(row["rank"])) for row in rows],
                    "mode": "fts",
                }
            except (sqlite3.Error, Exception):
                pass
    rows, total = QuestionRepository(db).list_questions(q=query, limit=limit, offset=offset)
    return {
        "total": total,
        "items": [_question_payload(q) for q in rows],
        "mode": "like",
    }


def _question_payload(question: Any, rank: float | None = None) -> dict[str, Any]:
    if isinstance(question, Question):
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
    else:
        item = {
            key: question.get(key)
            for key in (
                "id",
                "qid",
                "module",
                "second_level",
                "question_type",
                "stem",
                "options_json",
                "answer",
                "explanation",
                "source",
            )
        }
        item["options"] = item.pop("options_json", None)
    if rank is not None:
        item["rank"] = rank
    return item
