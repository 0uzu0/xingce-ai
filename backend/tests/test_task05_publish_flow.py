"""Task05 P1: 发布批次构建 / 校验 / 发布端点的真实 HTTP 流程。

覆盖前端契约（frontend/src/api/admin.ts 的 buildPublish / validatePublish /
publishBatch）以及兼容用的旧端点（``/admin/publish/validate``、``/admin/publish``）。
每个用例都通过 ``task05_api`` fixture 发真实 httpx 请求，数据库是该夹具独占的
临时 SQLite 文件，生产库不受影响。
"""
from __future__ import annotations

import json

import pytest
from sqlalchemy import select

from tests._task05_fixtures import (  # noqa: F401 - dependency gate
    admin_headers,
    pytestmark,
    task05_api,
)
from app.models import (
    DistillTask,
    KnowledgeCard,
    KnowledgeCardVersion,
    PublishBatch,
    Question,
    QuestionVersion,
)
from app.services.knowledge_aggregation_service import (
    aggregate_task,
    review_card_version,
)

api = task05_api("task05_publish_flow_api.sqlite3")

TEN_SECTIONS = {
    "考点定位": "削弱论证",
    "题目模型": "削弱型",
    "关键特征": "论据与结论之间存在跳跃",
    "推理链": "先找结论再找论据",
    "官方解法": "指出另有他因",
    "快速解法": "直接看选项是否切断联系",
    "易错点": "误选加强项",
    "母题抽象": "论证削弱母题",
    "适用边界": "只适用于单一论证",
    "关联知识": "因果倒置",
}

QUESTION_TEMPLATE = """\
---
试卷: Task05 publish sample
年份: 2025
模块: {subject}
题数: 1
---

## 第 1 题 <sub>qid {qid} · 逻辑判断</sub>

下列说法正确？

- **A** 甲
- **B** 乙

**答案**：A

**官方解析**：测试解析。
"""


def _question(session, qid: str, tmp_path, subject: str = "05-判断推理"):
    """Import one throw-away corpus file and return the persisted question."""
    from app.services.importer import import_corpus

    corpus = tmp_path / f"corpus-{qid}"
    paper_dir = corpus / subject
    paper_dir.mkdir(parents=True, exist_ok=True)
    (paper_dir / "sample.md").write_text(
        QUESTION_TEMPLATE.format(qid=qid, subject=subject), encoding="utf-8"
    )
    import_corpus(corpus, db=session)
    question = session.scalar(select(Question).where(Question.qid == qid))
    assert question is not None
    return question


def _approved_card(session, question, *, approve: bool = True):
    """Aggregate a distilled payload for ``question`` and optionally approve it."""
    version = session.scalar(
        select(QuestionVersion).where(QuestionVersion.question_id == question.id)
    )
    task = DistillTask(
        question_id=question.id,
        question_version_id=version.id if version else None,
        question_version_no=1,
        task_type="distill",
        source_id=question.qid,
        status="success",
        output_json=json.dumps(TEN_SECTIONS, ensure_ascii=False),
        model_name="test-model",
        prompt_version_name="v1",
    )
    session.add(task)
    session.flush()
    aggregate_task(session, task)
    card_version = session.scalar(
        select(KnowledgeCardVersion).order_by(KnowledgeCardVersion.id.desc())
    )
    if approve:
        review_card_version(session, int(card_version.id), True, "reviewer@example.com")
    session.commit()
    return card_version


def _build(client, headers, body=None):
    """POST /admin/publish/build and return the decoded response."""
    return client.post("/api/v1/admin/publish/build", json=body or {}, headers=headers)


# --------------------------------------------------------------------------- #
# 1. 显式 question_ids 构建批次
# --------------------------------------------------------------------------- #
def test_build_batch_with_explicit_question_ids(api, tmp_path):
    client, session = api
    headers = admin_headers(session)
    question = _question(session, "730101", tmp_path)
    card_version = _approved_card(session, question)

    response = _build(
        client, headers, {"question_ids": [int(question.id)], "note": "task05 显式构建"}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["batch_no"].startswith("PB-")
    assert body["status"] == "pending"
    assert body["affected_question_count"] == 1
    assert body["question_ids"] == [int(question.id)]
    assert body["note"] == "task05 显式构建"
    assert body["impact"]["changed_question_ids"] == [int(question.id)]
    assert body["impact"]["affected_question_count"] == 1

    batch = session.get(PublishBatch, body["batch_id"])
    assert batch is not None
    # ``affected_ids_json`` is a JSON column: it is already decoded.
    impact = batch.affected_ids_json
    assert int(card_version.card_id) in impact["card_ids"]


# --------------------------------------------------------------------------- #
# 2. 空 question_ids → 取"审批通过待发布"集合
# --------------------------------------------------------------------------- #
def test_build_batch_without_ids_uses_approved_questions(api, tmp_path):
    client, session = api
    headers = admin_headers(session)
    question = _question(session, "730102", tmp_path)
    _approved_card(session, question)

    response = _build(client, headers, {"question_ids": None})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["question_ids"] == [int(question.id)]
    assert body["created_by"] == "admin@example.com"


# --------------------------------------------------------------------------- #
# 3. 没有审批通过的知识卡 → 400 且错误可读
# --------------------------------------------------------------------------- #
def test_build_batch_without_ids_and_without_approved_is_400(api, tmp_path):
    client, session = api
    headers = admin_headers(session)
    question = _question(session, "730103", tmp_path)
    _approved_card(session, question, approve=False)

    response = _build(client, headers, {})
    assert response.status_code == 400, response.text
    assert "approved knowledge cards" in response.json()["detail"]


# --------------------------------------------------------------------------- #
# 4. 校验：结果落库到 validation_json（不再丢弃 JSON 检查）
# --------------------------------------------------------------------------- #
def test_validate_persists_result_into_batch(api, tmp_path):
    client, session = api
    headers = admin_headers(session)
    question = _question(session, "730104", tmp_path)
    _approved_card(session, question)

    build = _build(client, headers, {"question_ids": [int(question.id)]}).json()
    response = client.get(
        f"/api/v1/admin/publish/{build['batch_id']}/validate", headers=headers
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["ok"] is True
    assert result["question_count"] == 1
    assert result["affected_question_count"] == 1
    assert result["content_checks"][0]["approved"] is True

    session.expire_all()
    batch = session.get(PublishBatch, build["batch_id"])
    assert isinstance(batch.validation_json, dict)
    assert batch.validation_json["ok"] is True
    assert (
        batch.validation_json["content_checks"][0]["card_id"]
        == result["content_checks"][0]["card_id"]
    )
    assert batch.status == "pending"  # 校验成功不改状态


# --------------------------------------------------------------------------- #
# 5. 未校验就发布 → ok=False；校验后发布 → 卡与版本都变成 published
# --------------------------------------------------------------------------- #
def test_publish_batch_requires_validation_then_publishes(api, tmp_path):
    client, session = api
    headers = admin_headers(session)
    question = _question(session, "730105", tmp_path)
    card_version = _approved_card(session, question)

    build = _build(client, headers, {"question_ids": [int(question.id)]}).json()
    blocked = client.post(
        f"/api/v1/admin/publish/{build['batch_id']}/publish", headers=headers
    )
    assert blocked.status_code == 200, blocked.text
    assert blocked.json()["ok"] is False
    assert blocked.json()["status"] == "failed"

    second = _build(
        client, headers, {"question_ids": [int(question.id)], "note": "二次批次"}
    ).json()
    client.get(f"/api/v1/admin/publish/{second['batch_id']}/validate", headers=headers)
    published = client.post(
        f"/api/v1/admin/publish/{second['batch_id']}/publish", headers=headers
    )
    assert published.status_code == 200, published.text
    body = published.json()
    assert body["ok"] is True
    assert body["published_cards"] == 1

    session.expire_all()
    card = session.get(KnowledgeCard, int(card_version.card_id))
    assert card.status == "published"
    assert int(card.current_version_id or 0) == int(card_version.id)
    batch = session.get(PublishBatch, second["batch_id"])
    assert batch.status == "published"
    assert batch.published_by == "admin@example.com"
    assert batch.published_at is not None
    assert batch.validation_json["published_card_ids"] == [int(card.id)]


# --------------------------------------------------------------------------- #
# 6. 旧端点兼容：POST /admin/publish/validate 与 POST /admin/publish
# --------------------------------------------------------------------------- #
def test_legacy_publish_endpoints_still_work(api, tmp_path):
    client, session = api
    headers = admin_headers(session)
    question = _question(session, "730106", tmp_path)
    _approved_card(session, question)

    build = _build(client, headers, {"question_ids": [int(question.id)]}).json()
    legacy_validate = client.post(
        f"/api/v1/admin/publish/validate?batch_id={build['batch_id']}", headers=headers
    )
    assert legacy_validate.status_code == 200, legacy_validate.text
    assert legacy_validate.json()["ok"] is True

    legacy_publish = client.post(
        f"/api/v1/admin/publish?batch_id={build['batch_id']}&validator=legacy@example.com",
        headers=headers,
    )
    assert legacy_publish.status_code == 200, legacy_publish.text
    assert legacy_publish.json()["ok"] is True
    session.expire_all()
    assert session.get(PublishBatch, build["batch_id"]).published_by == "legacy@example.com"


# --------------------------------------------------------------------------- #
# 7. 校验失败不会被丢弃：空内容卡 → 批次 validation_failed 且 errors 落库
# --------------------------------------------------------------------------- #
def test_validate_rejects_empty_content_and_keeps_errors(api, tmp_path):
    client, session = api
    headers = admin_headers(session)
    question = _question(session, "730107", tmp_path)
    card_version = _approved_card(session, question)
    card_version.content = "   "
    session.commit()

    build = _build(client, headers, {"question_ids": [int(question.id)]}).json()
    result = client.get(
        f"/api/v1/admin/publish/{build['batch_id']}/validate", headers=headers
    ).json()
    assert result["ok"] is False
    assert any("empty content" in error for error in result["errors"])

    session.expire_all()
    batch = session.get(PublishBatch, build["batch_id"])
    assert batch.status == "validation_failed"
    assert any("empty content" in error for error in batch.validation_json["errors"])
    assert batch.validation_json["content_checks"][0]["content_length"] == 0


# --------------------------------------------------------------------------- #
# 8. 权限：非管理员不可访问发布链路
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "method,path",
    [
        ("get", "/api/v1/admin/publish/batches"),
        ("post", "/api/v1/admin/publish/build"),
        ("get", "/api/v1/admin/publish/1/validate"),
        ("post", "/api/v1/admin/publish/1/publish"),
    ],
)
def test_publish_endpoints_require_admin(api, method, path):
    client, _session = api
    response = getattr(client, method)(path, json={}) if method == "post" else client.get(path)
    assert response.status_code == 401, response.text
