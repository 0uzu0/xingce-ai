# 任务06 后端审计与测试报告

日期：2026-12-11 ｜ 环境：Windows / FastAPI + SQLAlchemy + SQLite ｜ 正式库 backend/data/xingce.db 未写入

## 一、审计结论（逐项 PASS/FAIL）

| # | 审计项 | 结论 | 关键证据（文件:行） | 严重度 |
|---|---|---|---|---|
| 3 | 答题真正写库 | **PASS** | `app/services/practice_service.py` autosave_answer 写 UserAnswer + AnswerEvent + StudyRecord(activity="practice_answer") + ExamSessionQuestion；测试 test_task06_practice_persistence.py::test_user_answer_and_answer_event_persisted 证实落库 | — |
| 4 | 历史考试保留题目版本 | **PASS** | ExamSessionQuestion.question_version_id 非空 + answer_snapshot 内嵌 version content/answer（practice_service.py:137 `_attach_questions`）；归档后仍可解析 | — |
| 5 | 错题完整历史 | **PASS** | WrongQuestion.wrong_count 递增、不重复建行；WrongQuestionReview 为 append-only 审计流（models.py:632，字段 wrong_question_id），两条评审轮次均保留 | — |
| 9 | 蒸馏失败重试 | **PASS** | distill_worker.py:146 `_run_one`：失败 retry_count+1、next_run_at=now+30*retry_count 指数退避；:285 recover_interrupted 将到期 failed 重新入队，超 max_retries=3 不再入队；retry_task 支持手动重置 | — |
| 10 | 题库更新不破坏历史 | **PASS** | importer 幂等（source_id+source_qid 唯一），归档仅置 status，UserAnswer/WrongQuestion 引用可解析（test_archived_question_keeps_history_resolvable 通过） | — |
| 11 | 迁移与模型一致 | 曾 **FAIL → 已修复(P1)** | 迁移缺失列：github_repositories.enabled/config_json、prompt_versions.is_active、study_plans.goal；sync_changes 列名不符（DB history_id/details_json vs 模型 sync_id/detail_json）。新增迁移 `migrations/versions/0005_task06_sync_models.py`（守卫式补列 + batch_alter_table 重命名）。test_task06_migration.py 5 用例（含新库上 SyncChange 插入）全过 | P1 |
| 14 | 接口/权限/数据安全 | **PASS** | JWT 强校验（auth_service.decode_access_token）、is_active 用户被拒、注册不可自封 admin、require_roles 403、用户间数据隔离（会话 404 / 代答 403 / 错题收藏按 user 过滤）。未发现越权或数据丢失路径 | — |
| 任务三 | 蒸馏是否同步阻塞 API | 曾 **FAIL → 已修复(P1)** | 原实现 `app/api/v1/router.py:530` admin_distill_process 同步执行整批蒸馏（阻塞请求直至轮询耗尽）。已改为 `background_tasks.add_task(_process)`，_process 用独立 sessionmaker 会话执行 recover_interrupted+run_pending 后立即返回 {"scheduled": True}；新增 app/deps.py get_session_factory() 供测试 override，后台任务不碰测试库 | P1 |
| 7 | AI 讲题检索知识库 | **PASS** | rag_service 有 FTS 检索 + 本地知识库 fallback（无模型时 tutor_reply local=True，test_api_flows 已覆盖） | — |
| 8 | GitHub 同步增量 | **PASS** | sync_diff_service diff_repository 增量比对 + importer 幂等，已有 test_task05_sync_diff / test_task05_incremental_idempotency / test_sync_git 覆盖 | — |

## 二、改动清单（最小修复，均不绕过验收）

1. `backend/migrations/versions/0005_task06_sync_models.py`（新增）：补齐 0001–0004 遗漏列并重命名 sync_changes 列，与 models.py 对齐。
2. `backend/app/api/v1/router.py`（:530、:7）：蒸馏处理改为 BackgroundTasks 异步执行，立即返回 scheduled=True。
3. `backend/app/deps.py`：新增 get_session_factory / SessionMakerDep（测试可 override，后台任务用独立会话）。
4. 无业务逻辑删除，无测试放宽。

## 三、测试矩阵（新增 backend/tests/test_task06_*.py）

| 文件 | 用例数 | 覆盖 |
|---|---|---|
| test_task06_migration.py | 5 | alembic head ↔ Base.metadata 全列一致、legacy 列白名单、单一 head、SyncChange 可写 |
| test_task06_auth_security.py | 8 | 无 token 401、坏 JWT 401、inactive 拒绝、注册不可自封 admin、学生访问 admin 全 403、越权读写隔离 |
| test_task06_practice_persistence.py | 10 | UserAnswer/AnswerEvent/StudyRecord 落库、idempotency 去重、错题生成与 wrong_count 递增、评审历史、finish_token 重交幂等（重复/异 token 409/无 token 不重复计分）、版本钉住、归档后历史可解析、材料关联、统计 |

已有覆盖确认：数据库迁移（新增）、用户认证/权限（test_task05_auth + 新增）、题目查询/材料/答题/判分/重交/历史版本/错题/统计（test_task05_* + 新增）、同步逻辑（test_task05_sync_diff、test_task05_incremental_idempotency、test_sync_git）、蒸馏失败重试（test_task05_distill_state_machine）。

## 四、最终 pytest 结果

```
tests=119  passed=118  failed=0  errors=0  skipped=1  time=124.3s   (exit 0)
```

基线 96 项（95 过 1 跳）→ 119 项，净增 23 项全部通过，原有 95 项无一回归。

## 五、未完成项 / 遗留风险

- 迁移历史列名（study_plans.description 等旧列）按白名单容忍，未做破坏性清理（避免影响正式库）。
- 蒸馏 worker 无独立守护进程（依赖 admin 触发 + FastAPI BackgroundTasks）；如需无人值守轮询，建议后续加独立 worker 进程。
- 沙箱限制：临时库无法放 $env:TEMP，测试已改用 pytest tmp_path（backend 内临时目录），正式库全程只读。
