"""Repository helpers for practice session and exam report data."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import ExamSession, ExamSessionQuestion

try:
    from app.models import ExamReport
except ImportError:  # ExamReport lands with the parallel model change
    ExamReport = None  # type: ignore[assignment,misc]


class PracticeRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_session(self, session_id: int, user_id: int | None = None) -> ExamSession | None:
        stmt = (
            select(ExamSession)
            .options(selectinload(ExamSession.session_questions))
            .where(ExamSession.id == session_id)
        )
        if user_id is not None:
            stmt = stmt.where(ExamSession.user_id == user_id)
        return self.db.scalar(stmt)

    def session_items(self, session_id: int) -> list[ExamSessionQuestion]:
        return list(
            self.db.scalars(
                select(ExamSessionQuestion)
                .where(ExamSessionQuestion.session_id == session_id)
                .order_by(ExamSessionQuestion.seq)
            )
        )

    def existing_report(self, session_id: int) -> ExamReport | None:
        if ExamReport is None:
            return None
        return self.db.scalar(select(ExamReport).where(ExamReport.session_id == session_id))

    def add_report(self, report: ExamReport) -> ExamReport:
        self.db.add(report)
        self.db.flush()
        return report
