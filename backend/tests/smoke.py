"""Standalone smoke test for backend routes and corpus importer."""
from __future__ import annotations

import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
os.environ.setdefault("XINGCE_DATABASE_URL", f"sqlite:///{BACKEND / 'data' / 'smoke.db'}")

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import Question, User
from app.services.auth_service import create_access_token, hash_password
from app.services.importer import consistency_check, import_corpus
from app.config import settings

engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
Base.metadata.create_all(engine)
TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def override_db():
    with TestingSession() as db:
        yield db


app.dependency_overrides[get_db] = override_db

with TestingSession() as db:
    db.add(User(email="admin@example.com", hashed_password=hash_password("Passw0rd!"), role="admin", is_active=True))
    db.flush()
    token, _ = create_access_token(1, "admin")
    import_result = import_corpus(Path(settings.source_path), db=db)
    assert import_result["added"] > 0, import_result
    check = consistency_check(db)
    assert check["ok"], check
    second = import_corpus(Path(settings.source_path), db=db)
    assert second["added"] == 0 and second["modified"] == 0, second
    print("IMPORT", import_result)
    print("CHECK", check)

headers = {"Authorization": f"Bearer {token}"}
with TestClient(app) as client:
    health = client.get("/api/v1/health")
    assert health.status_code == 200, health.text
    login = client.post("/api/v1/auth/login", json={"email": "admin@example.com", "password": "Passw0rd!"})
    assert login.status_code == 200, login.text
    questions = client.get("/api/v1/questions", headers=headers, params={"limit": 5})
    assert questions.status_code == 200, questions.text
    assert questions.json()["total"] > 3000, questions.text[:500]
    search = client.get("/api/v1/search", headers=headers, params={"q": "判断", "limit": 5})
    assert search.status_code == 200, search.text
    session = client.post("/api/v1/practice/sessions", headers=headers, json={"limit": 5})
    assert session.status_code == 200, session.text
    sid = session.json()["id"]
    qid = session.json()["questions"][0]["question_id"]
    saved = client.post(f"/api/v1/practice/sessions/{sid}/answers", headers=headers, json={"question_id": qid, "answer": "B"})
    assert saved.status_code == 200, saved.text
    finished = client.post(f"/api/v1/practice/sessions/{sid}/finish", headers=headers)
    assert finished.status_code == 200, finished.text
    print("API_OK", {"health": health.json(), "questions": questions.json()["total"], "session": sid})

print("SMOKE_OK")
