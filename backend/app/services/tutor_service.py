"""AI tutor. Uses only the local corpus and persisted knowledge base.

An OpenAI-compatible HTTP model is consulted *only* when XINGCE_AI_ENABLED=true
and XINGCE_AI_BASE_URL is configured; otherwise the local explanation is
returned verbatim. No third-party model call is made by default.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import KnowledgeCard, Question, QuestionVersion
from app.schemas import TutorRequest
from app.services.practice_service import grade_answer


def _local_answer(db: Session, request: TutorRequest) -> tuple[str, list[dict[str, str]], str]:
    question = db.get(Question, request.question_id)
    if question is None:
        from app.errors import NotFoundError

        raise NotFoundError("question not found")
    if request.question_version_id is not None:
        version = db.scalar(
            select(QuestionVersion).where(
                QuestionVersion.id == request.question_version_id,
                QuestionVersion.question_id == question.id,
            )
        )
        if version is not None:
            explanation = version.explanation_snapshot or question.explanation
        else:
            explanation = question.explanation
    else:
        explanation = question.explanation
    citations = [
        {
            "type": "official_explanation",
            "qid": question.qid,
            "source": question.source or "local corpus",
            "excerpt": explanation[:300],
        }
    ]
    cards = db.scalars(
        select(KnowledgeCard).where(KnowledgeCard.point_id == question.module).limit(3)
    )
    for card in cards:
        citations.append(
            {
                "type": "knowledge_card",
                "title": card.title,
                "source": f"knowledge_card:{card.id}",
                "excerpt": (card.content or "")[:280],
            }
        )
    prefix = ""
    if request.user_answer is not None:
        correct = grade_answer(request.user_answer, question.answer)
        prefix = "你的作答正确。" if correct else f"你的作答不正确，参考答案：{question.answer}。"
    content = f"{prefix}{explanation.strip()}"
    return content, citations, "local"


def ask_tutor(db: Session, request: TutorRequest) -> dict[str, Any]:
    local_content, citations, source = _local_answer(db, request)
    base_url = getattr(settings, "ai_base_url", None) or os.getenv("XINGCE_AI_BASE_URL")
    enabled = bool(getattr(settings, "ai_enabled", False)) or os.getenv("XINGCE_AI_ENABLED", "").lower() in {
        "1",
        "true",
        "yes",
    }
    model = getattr(settings, "ai_model", None) or os.getenv("XINGCE_AI_MODEL", "deepseek-chat")
    api_key = getattr(settings, "ai_api_key", None) or os.getenv("XINGCE_AI_API_KEY")
    if not (enabled and base_url and api_key):
        return {
            "answer": local_answer_text(local_answer := _build_local_text(request, local_answer[0], citations)),
            "citations": citations,
            "source": source,
            "model": None,
        }

    system = (
        "你是一位公务员考试辅导老师。只依据提供的官方解析与本地知识卡回答。"
        "不得编造题目、答案或知识点；若材料没有依据，就说明材料不足。"
    )
    user_payload = json.dumps(
        {
            "question": request.question,
            "user_answer": request.user_answer,
            "local_explanation": local_answer,
            "knowledge": citations,
        },
        ensure_ascii=False,
    )
    body = json.dumps(
        {
            "model": settings.ai_model if hasattr(settings, "ai_model") else model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user_body(request, user_payload)},
            ],
            "temperature": 0.2,
        },
        ensure_ascii=False,
    ).encode("utf-8")
    endpoint = base_url.rstrip("/") + "/chat/completions"
    req = urllib.request.Request(
        endpoint,
        data=body,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            data = json.loads(response.read().decode("utf-8"))
        answer = data["choices"][0]["message"]["content"]
        return {"answer": answer, "citations": citations, "source": "model"}
    except (urllib.error.URLError, KeyError, ValueError, OSError) as exc:
        from app.errors import BadGatewayError

        raise BadRequestError(f"configured model unavailable: {exc}") from exc


def user_body(request: TutorRequest, question_text: str) -> str:
    return f"{question}\n\n用户问题：{request.message}"


def _local_placeholder() -> None:  # pragma: no cover - kept out of the call path
    return None


def tutor_answer(db: Session, request: TutorRequest) -> dict[str, Any]:
    answer, citations, source = _local_answer(db, request)
    if not (settings.ai_enabled and settings.ai_base_url):
        return {
            "answer": answer,
            "source": "local",
            "citations": citations,
            "question_id": request.question_id,
            "question_version_id": request.question_version_id,
            "model_config_id": None,
        }
    # Optional model path: still grounded in the same local snapshot.
    base = (settings.ai_base_url or "").rstrip("/")
    prompt = {
        "model": settings.ai_model,
        "messages": [
            {
                "role": "system",
                "content": "Use only the supplied official explanation and knowledge cards. "
                "If the answer is absent, say you do not know.",
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "question": request.question_id,
                        "user_question": request.message,
                        "official_explanation": answer,
                        "knowledge": citations,
                    },
                    ensure_ascii=False,
                ),
            },
        ],
    }
    payload = json.dumps(payload if False else prompt, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        f"{base}/chat/completions",
        data=payload,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {settings.ai_api_key}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=settings.ai_timeout_seconds) as response:
            body = json.loads(response.read().decode("utf-8"))
        text = body["choices"][0]["message"]["content"]
        return {
            "answer": text,
            "source": "model",
            "knowledge": citations,
            "question_id": request.question_id,
        }
    except (urllib.error.URLError, KeyError, ValueError, TimeoutError):
        return {
            "answer": answer,
            "source": "local-fallback",
            "knowledge": citations,
            "question_id": request.question_id,
        }
