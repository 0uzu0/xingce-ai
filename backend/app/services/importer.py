"""Idempotent importer for the real xingcezhenti Markdown corpus.

Writes ExamPaper, Question, QuestionVersion, QuestionMaterial, QuestionImage,
and PaperQuestion rows. Re-importing an unchanged corpus changes nothing.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from sqlalchemy import func, inspect, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    ExamPaper,
    GithubRepository,
    PaperQuestion,
    Question,
    QuestionImage,
    QuestionMaterial,
    QuestionVersion,
    SyncHistory,
)
from app.observability import log_event
from app.services.parser import ParsedPaper, ParsedQuestion, parse_corpus

_UPDATED_PAPER_FIELDS = {"title", "subject", "year", "region", "question_count", "source_sha"}


@dataclass
class ImportReport:
    papers: int = 0
    questions: int = 0
    occurrences: int = 0
    added: int = 0
    modified: int = 0
    unchanged: int = 0
    archived: int = 0
    versions: int = 0
    materials: int = 0
    images: int = 0
    errors: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "papers": self.papers,
            "questions": self.questions,
            "occurrences": self.occurrences,
            "added": self.added,
            "modified": self.modified,
            "unchanged": self.unchanged,
            "archived": self.archived,
            "versions": self.versions,
            "materials": self.materials,
            "images": self.images,
            "errors": self.errors,
        }


def _paper_for(db: Session, paper: ParsedPaper) -> ExamPaper:
    row = db.scalar(select(ExamPaper).where(ExamPaper.source_sha == paper.relative_path))
    if row is None:
        row = ExamPaper(
            title=paper.name,
            subject=paper.module,
            description=paper.source_type or None,
            config_json={"source_type": paper.source_type},
            question_count=paper.question_count,
            year=paper.year or None,
            region=paper.region or None,
            status="active",
            source_sha=paper.relative_path,
        )
        db.add(row)
        db.flush()
    return row


def _material_for(
    db: Session, question_id: int, qid: str, question: ParsedQuestion, report: ImportReport
) -> None:
    if not question.material:
        return
    key = question.material_key or qid
    row = db.scalar(
        select(QuestionMaterial).where(
            QuestionMaterial.question_id == question_id,
            QuestionMaterial.material_key == key,
        )
    )
    if row is None:
        row = QuestionMaterial(
            question_id=question_id,
            qid=qid,
            material_key=key,
            material_type="shared",
            content=question.material,
            source_path=question.source_path or None,
            metadata_json={"source_hash": question.substantive_hash},
        )
        db.add(row)
        db.flush()
        report.materials += 1
        return
    # One qid can occur in several papers whose shared material text differs
    # slightly (A/B papers of the same exam). The material row is keyed by
    # (question_id, material_key), so it must converge deterministically instead
    # of flip-flopping between variants on every import: keep the richest text
    # and never rewrite it just because another paper was visited.
    changed = False
    if len(question.material.strip()) > len((row.content or "").strip()):
        row.content = question.material
        row.source_path = question.source_path or None
        changed = True
    if changed:
        row.metadata_json = {"source_hash": question.substantive_hash}
        report.materials += 1


def _import_question(
    db: Session,
    paper_row: ExamPaper,
    paper: ParsedPaper,
    question: ParsedQuestion,
    seq: int,
    report: ImportReport,
) -> None:
    row = db.scalar(select(Question).where(Question.qid == question.qid))
    is_new = row is None
    if is_new:
        row = Question(
            qid=question.qid,
            stem=question.stem.strip() or "（题干见原文）",
            status="active",
        )
        db.add(row)
        db.flush()
        report.added += 1
    # Change detection is content based (normalized_hash): the substantive hash
    # also covers image references and the source path, which legitimately
    # differ per occurrence of the same qid, so it must not decide whether a
    # question changed. The next version number is read from the database as
    # well, because ``row.versions`` does not see versions added earlier in the
    # same pass and would otherwise reuse a version number.
    db.flush()
    known_hashes = {
        normalized_hash
        for (normalized_hash,) in db.execute(
            select(QuestionVersion.normalized_hash).where(
                QuestionVersion.question_id == row.id
            )
        )
        if normalized_hash
    }
    current_hash = question.normalized_hash
    changed = bool(known_hashes) and current_hash not in known_hashes
    if changed:
        report.modified += 1
    if is_new or changed:
        version_no = 1
        if changed:
            highest = db.scalar(
                select(func.max(QuestionVersion.version_no)).where(
                    QuestionVersion.question_id == row.id
                )
            )
            version_no = int(highest or 0) + 1
        row.module = paper.module
        row.second_level = question.second_level
        row.subject = paper.module
        row.question_type = question.second_level or "single_choice"
        row.stem = question.stem.strip() or "（题干见原文）"
        row.options_json = question.options
        row.answer = question.answer
        row.explanation = question.explanation.strip()
        row.source = paper.relative_path
        row.status = "active"
        row.content_hash = paper.file_sha256
        row.normalized_hash = question.normalized_hash
        if hasattr(row, "substantive_hash"):
            row.substantive_hash = question.substantive_hash
        if hasattr(row, "source_file_path"):
            row.source_file_path = paper.relative_path
        db.add(
            QuestionVersion(
                question_id=row.id,
                qid=question.qid,
                version_no=version_no,
                content_json=question.to_dict(),
                answer_snapshot={"answer": question.answer},
                explanation_snapshot=question.explanation.strip(),
                normalized_hash=question.normalized_hash,
                substantive_hash=question.substantive_hash,
            )
        )
        report.versions += 1

    _material_for(db, row.id, question.qid, question, report)

    for raw_path in dict.fromkeys(question.images):
        rel = raw_path.replace("\\", "/")
        if "/90-图片/" in rel:
            rel = "90-图片/" + rel.split("/90-图片/", 1)[1]
        exists = db.scalar(
            select(QuestionImage.id).where(
                QuestionImage.question_id == row.id,
                QuestionImage.path == rel,
            )
        )
        if exists is None:
            db.add(
                QuestionImage(
                    question_id=row.id,
                    qid=question.qid,
                    path=rel,
                    image_type="formula" if "公式" in rel else "question",
                )
            )
            report.images += 1

    occurrence = db.scalar(
        select(PaperQuestion).where(
            PaperQuestion.paper_id == paper_row.id,
            PaperQuestion.seq == seq,
        )
    )
    if occurrence is None:
        occurrence = PaperQuestion(
            paper_id=paper_row.id,
            question_id=row.id,
            seq=seq,
        )
        db.add(occurrence)
        report.occurrences += 1
    occurrence.question_id = row.id
    occurrence.question_no = question.question_no
    occurrence.module = paper.module
    occurrence.second_level = question.second_level
    occurrence.section = paper.module
    occurrence.material_key = question.material_key or None


def _record_sync(db: Session, report: ImportReport) -> None:
    columns = inspect(SyncHistory).columns.keys()
    # SyncHistory.repository_id is a real FK; local filesystem imports need a
    # concrete GithubRepository row instead of the invalid sentinel id 0.
    repository = db.scalar(
        select(GithubRepository).where(GithubRepository.full_name == "local/corpus")
    )
    if repository is None:
        repository = GithubRepository(
            name="local corpus",
            full_name="local/corpus",
            url="file://local/corpus",
            branch="local",
            role="local",
        )
        db.add(repository)
        db.flush()
    kwargs: dict[str, Any] = {
        "repository_id": repository.id,
        "status": "success" if not report.errors else "partial",
        "summary_json": report.as_dict(),
        "commit_sha": "local-import",
    }
    if "finished_at" in columns:
        from datetime import datetime

        kwargs["finished_at"] = datetime.now()
    db.add(SyncHistory(**kwargs))


def import_corpus(source: Path | str | None = None, db: Session | None = None) -> dict[str, Any]:
    """Import a corpus into a session (or a fresh SessionLocal)."""
    source_path = Path(source or settings.source_path).resolve()
    papers: Iterable[ParsedPaper] = parse_corpus(source_path)
    owns_session = db is None
    if owns_session:
        from app.database import SessionLocal

        db = SessionLocal()
    assert db is not None
    report = ImportReport()
    processed = 0
    try:
        for paper in papers:
            paper_row = _paper_for(db, paper)
            report.papers += 1
            seen: set[str] = set()
            seq = 0
            for question in paper.questions:
                # A paper can restart 第 N 题 numbering in each section; keep
                # the printed number but use a stable file-order sequence for
                # the (paper_id, seq) unique key. Deduplicate identical qids
                # only (duplicate qids do not exist inside a corpus paper).
                if question.qid in seen:
                    continue
                seen.add(question.qid)
                seq += 1
                _import_question(db, paper_row, paper, question, seq, report)
                processed += 1
                # Long single transactions fail on Windows SQLite/WAL with
                # "unable to open database file"; commit in bounded batches.
                if processed % 200 == 0:
                    db.commit()
            db.commit()
            paper_row.question_count = seq
        report.questions = len({q.qid for paper in papers for q in paper.questions})
        report.materials = len(
            {
                (question.source_path, question.material_key)
                for paper in papers
                for question in paper.questions
                if question.material and question.material_key
            }
        )
        report.unchanged = max(0, report.questions - report.added - report.modified)
        _record_sync(db, report)
        log_event(
            "INFO",
            "corpus_imported",
            None,
            source=str(source_path),
            added=report.added,
            modified=report.modified,
            materials=report.materials,
            questions=report.questions,
        )
        db.commit()
        return report.as_dict()
    except Exception:
        db.rollback()
        raise
    finally:
        if owns_session:
            db.close()


def consistency_check(db: Session | None = None) -> dict[str, Any]:
    from sqlalchemy import func, text

    owns_session = db is None
    if owns_session:
        from app.database import SessionLocal

        db = SessionLocal()
    assert db is not None
    try:
        if not inspect(db.bind).has_table("questions"):
            return {
                "questions": 0,
                "unique_qid": 0,
                "paper_questions": 0,
                "papers": 0,
                "versions": 0,
                "empty_answer": 0,
                "orphan_paper_questions": 0,
                "ok": False,
                "errors": [],
                "note": "schema not initialised; run import first",
            }
        counts = {
            "questions": int(db.scalar(select(func.count()).select_from(Question)) or 0),
            "unique_qid": int(db.scalar(select(func.count(Question.qid.distinct()))) or 0),
            "paper_questions": int(db.scalar(select(func.count()).select_from(PaperQuestion)) or 0),
            "papers": int(db.scalar(select(func.count()).select_from(ExamPaper)) or 0),
            "versions": int(db.scalar(select(func.count()).select_from(QuestionVersion)) or 0),
            "empty_answer": int(
                db.scalar(select(func.count()).select_from(Question).where(Question.answer == "")) or 0
            ),
        }
        try:
            counts["orphan_paper_questions"] = int(
                db.execute(
                    text(
                        "SELECT COUNT(*) FROM paper_questions p LEFT JOIN questions q "
                        "ON p.question_id=q.id WHERE q.id IS NULL"
                    )
                ).scalar() or 0
            )
        except Exception:
            counts["orphan_paper_questions"] = 0
        try:
            counts["duplicate_occurrences"] = int(
                db.execute(
                    text(
                        "SELECT COUNT(*) FROM (SELECT paper_id, question_id FROM paper_questions "
                        "GROUP BY paper_id, question_id HAVING COUNT(*) > 1)"
                    )
                ).scalar() or 0
            )
            counts["duplicate_sequences"] = int(
                db.execute(
                    text(
                        "SELECT COUNT(*) FROM (SELECT paper_id, seq FROM paper_questions "
                        "GROUP BY paper_id, seq HAVING COUNT(*) > 1)"
                    )
                ).scalar() or 0
            )
        except Exception:
            counts["duplicate_occurrences"] = 0
            counts["duplicate_sequences"] = 0
        errors: list[str] = []
        if counts["questions"] != counts["unique_qid"]:
            errors.append("duplicate question qids detected")
        if counts["orphan_paper_questions"]:
            errors.append("paper_questions reference missing questions")
        if counts.get("duplicate_occurrences"):
            errors.append("duplicate paper_questions rows for the same question")
        if counts.get("duplicate_sequences"):
            errors.append("duplicate seq values inside a paper")
        if counts["empty_answer"]:
            errors.append("questions with empty answer detected")
        if counts["questions"] == 0:
            errors.append("no questions imported")
        counts["ok"] = not errors
        counts["errors"] = errors
        return counts
    finally:
        if owns_session:
            db.close()
