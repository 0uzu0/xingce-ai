"""Knowledge cards/points/relations CRUD and graph queries."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import KnowledgeCard, KnowledgePoint, KnowledgeRelation
from app.schemas import KnowledgeCardCreate, KnowledgePointCreate, KnowledgeRelationCreate


def list_points(db: Session) -> list[KnowledgePoint]:
    return list(db.scalars(select(KnowledgePoint).order_by(KnowledgePoint.id)))


def create_point(db: Session, payload: KnowledgePointCreate) -> KnowledgePoint:
    row = KnowledgePoint(**payload.model_dump(exclude_unset=True))
    db.add(row)
    db.flush()
    return row


def list_cards(db: Session, point_id: int | None = None) -> list[KnowledgeCard]:
    stmt = select(KnowledgeCard)
    if point_id is not None:
        stmt = stmt.where(KnowledgeCard.point_id == point_id)
    return list(db.scalars(stmt.order_by(KnowledgeCard.id)))


def create_card(db: Session, payload: KnowledgeCardCreate) -> KnowledgeCard:
    row = KnowledgeCard(**payload.model_dump(exclude_unset=True))
    db.add(row)
    db.flush()
    return row


def list_relations(db: Session, question_id: int | None = None) -> list[KnowledgeRelation]:
    stmt = select(KnowledgeRelation).options(selectinload(KnowledgeRelation.to_point))
    if question_id is not None:
        stmt = stmt.where(KnowledgeRelation.from_question_id == question_id)
    return list(db.scalars(stmt.order_by(KnowledgeRelation.id)))


def create_relation(db: Session, payload: KnowledgeRelationCreate) -> KnowledgeRelation:
    row = KnowledgeRelation(**payload.model_dump(exclude_unset=True))
    db.add(row)
    db.flush()
    return row
