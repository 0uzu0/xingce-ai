# 专项任务 05 后端缺口修复报告（GitHub 自动同步 + AI 知识增量蒸馏）

- 修复范围：仅 `backend/`（外加本报告与运行时产物目录 `docs/`，`frontend/`、`deploy/`、`.github/` 未改动）
- 依赖：未新增任何第三方依赖（`ThreadPoolExecutor` 来自标准库 `concurrent.futures`）
- 数据库：**未新增 alembic 版本**（结论见 §7「数据库迁移说明」）
- 测试结论：全量 `python -m pytest -q` → **148 passed, 1 skipped, 0 failed（收集 149）**；`python -m pytest -q -k task05` → **58 passed, 1 skipped, 90 deselected**（task05 基线为 28 passed / 1 skipped，本次新增 30 条）

---

## 1. 改动文件清单

| 文件 | 类型 | 说明 |
| --- | --- | --- |
| `backend/app/services/distill_worker.py` | 修改 | 十段校验 → `review_required`；`concurrency` 真正生效 |
| `backend/app/services/knowledge_aggregation_service.py` | 修改 | 蒸馏校验/审查标记聚合、标准考点编码、待审列表与单卡载荷、影响分析补 `affected_question_count` |
| `backend/app/services/publish_service.py` | 修改 | `validation_json` 落库、逐卡 SAVEPOINT、审批通过待发布题目集查询 |
| `backend/app/services/sync_facade.py` | 修改 | `sync()` 签名统一（`repo_id`/`base_commit`/`head_commit`）+ 幂等增量 |
| `backend/app/services/github_service.py` | 修改 | `SyncReport`/`sync_repository()` 透传 `base_commit`/`head_commit` |
| `backend/app/services/sync_diff_service.py` | 修改 | `record_sync_history()` 把 base/head commit 写入 `summary_json` |
| `backend/app/services/sync_report_service.py` | **新增** | Markdown/JSON 报告生成、落库 `update_reports`、按 history_id 回读 |
| `backend/app/schemas.py` | 修改 | `SyncRequest` 增加 `repo_id` / `base_commit` / `head_commit` |
| `backend/app/api/v1/router.py` | 修改 | 待审队列/审核、发布批次构建·校验·发布、`/admin/sync` 修复、报告回读端点 |
| `backend/tests/_task05_fixtures.py` | **新增** | 临时 SQLite / 独立 TestClient / 管理员令牌夹具 |
| `backend/tests/test_task05_knowledge_review.py` | **新增** | 12 用例 |
| `backend/tests/test_task05_publish_flow.py` | **新增** | 11 用例 |
| `backend/tests/test_task05_sync_report.py` | **新增** | 7 用例 |

既有测试文件（`test_backend.py`、`test_api_flows.py`）在本次修复前就有未提交改动（属其它任务的夹具/断言调整），本次**没有**为了让新语义通过而修改任何既有断言；`grep -n "review_required|standard_point_id|affected_question_count" backend/tests/test_*.py` 的结果显示既有用例均未断言旧行为，因此无需同步更新。

---

## 2. P1-1 蒸馏 JSON 十段校验 + `review_required`

### 改动

- `backend/app/services/distill_worker.py:185` `_apply_result()`：模型输出先经 `evaluate_distillation()` 校验，再经 `ensure_review_flags()` 补齐载荷级审查标记，并把**判定所用的 flag 列表写回输出**（`result["review_flags"] = ...`），`task.output_json` 因此与状态一致：

```python
208:        ensure_review_flags(result, question=question)
215:            task.status = REVIEW_REQUIRED_STATUS
218:            return REVIEW_REQUIRED_STATUS
```

  - `distill_worker.py:27` 新增常量 `REVIEW_REQUIRED_STATUS = "review_required"`；`ACTIVE_STATUSES` 已包含该状态，`/admin/distill/process` 会自动跳过它，`retry/pause/resume/cancel` 语义不变。
  - 失败路径 `_fail_task()`（`distill_worker.py:172`）保留原「retry_count+1 + 退避 `next_run_at`」逻辑；`review_required` 不计入失败、不重试。
- `backend/app/services/knowledge_aggregation_service.py:976` `evaluate_distillation(payload, *, question=None)`：按需求文档十段结构（考点定位/题目模型/关键特征/推理链/官方解法/快速解法/易错点/母题抽象/适用边界/关联知识）判断缺失段；同时做**不确定标记**检测：
  - `knowledge_aggregation_service.py:923` `_suspect_analysis_flags()` 扫描 `推理链/官方解法/快速解法/易错点` 文本中的「解析疑似有误 / 答案存疑 / 需人工复核」等标记；
  - 缺答案（题面 `answer` 为空）、缺图片（文本含 `<img>`/`![](` 但 `question.images` 为空）、解析疑似有误 → 各自生成 `missing_answer` / `missing_image` / `suspected_analysis:*` 标记。
- **审查标记一致性方案（已在 docstring 说明）**：标记优先读模型输出自身字段（`review_flags` / `review_required` / `needs_review` / `uncertainty` / `uncertainties`，见 `_REVIEW_FLAG_FIELDS`）；模型不输出时由聚合层 `knowledge_aggregation_service.py:948` `ensure_review_flags()` 依据题面证据补齐（并在 `aggregate_task` 的 `:599` 调用），最终 `review_flags` 与任务状态同源写入 `task.output_json`。`uncertainty=""`/`[]` 等空值不算标记（`_FALSY_FLAG_TEXT`）。
- 返回结构：`{"ok": bool, "section_count": int, "missing_sections": [中文标签...], "flags": [...], "reasons": [str...]}`（注意 `reasons` 为复数列表）；`review_required` 时任务 `error_message = "review_required: 缺少段落 易错点; 标记 suspected_analysis:..."`（`backend/app/services/distill_worker.py:215-217`，`reason[:2000]`），`distill_tasks` 表**没有** `result_json` 列，所以原因只落在 `error_message`，完整判定现场留在 `output_json`（含 `review_flags`）。

### 验证

```
backend> python -m pytest tests/test_task05_knowledge_review.py -q
12 passed
```

用例覆盖（`backend/tests/test_task05_knowledge_review.py:137` 起）：
- 空 dict → `run_pending` 后 `task.status == "review_required"`，`error_message` 以 `"review_required:"` 开头（用例 `test_worker_marks_incomplete_or_flagging_payload_review_required`）；
- 缺一段（`{"考点定位","题目模型",...}` 去掉 `易错点`）→ `evaluate_distillation(...)["missing_sections"] == ["易错点"]`、`ok is False`；
- 完整十段 → `ok is True`，worker 落 `status == "success"`；
- 带 `review_flags: ["needs_review"]` / `uncertainty: "答案存疑"` → `review_required`，且 `output_json["review_flags"]` 与标记一致；
- `官方解法: "解析疑似有误，待人工确认"` → `suspected_analysis:*` 标记触发 `review_required`。

---

## 3. P1-2 知识卡待审核队列 + 审核端点

### 改动

- `backend/app/api/v1/router.py:515` `GET /admin/knowledge/pending?limit=50&status=pending_review`：`limit` 由 `Query(50, ge=1, le=200)` 约束，`status` 支持 `pending_review|approved|rejected|all`；实现委托 `knowledge_aggregation_service.list_pending_cards()`（`:1174`），元素字段严格为前端契约的 11 项：
  `version_id, card_id, point_name, card_title, version_no, status, source_qid, model, prompt_version, created_at, content_preview`
  （`content_preview` = `re.sub(r"\s+", " ", content)[:120]`，纯文本单行、最长 120 字符；契约 11 项之外还额外返回一个 `review_flags`（`:1146`，取自 `version.metadata_json` / `card.metadata_json`），属**超集**，不破坏前端契约）。
- `backend/app/api/v1/router.py:538` `POST /admin/knowledge/{version_id}/review`：请求体 `KnowledgeReviewRequest{action, note}`；`action not in ("approve","reject") → 400 BadRequestError("action must be 'approve' or 'reject'")`；内部调用 `knowledge_aggregation_service.review_card_version(db, version_id, approve, reviewer)`（`:811`，reviewer = `admin.email`），回包用 `card_version_payload()`（`:1150`）返回**与列表同构**的元素，并补 `reviewed_by` / `action` / 可选 `note`。
- 审核副作用沿用既有实现：只审 `pending_review/approved/rejected` 版本；`approve` 时若该卡尚无已发布版本，最新版本成为卡片 `current_version_id`。

### 验证

```
backend> python -m pytest tests/test_task05_knowledge_review.py -q
12 passed   (其中 4 条覆盖本端点：列表字段、approve、reject、非法 action→400、非管理员→403)
```

---

## 4. P1-3 发布批次构建 / 校验 / 发布端点

### 改动（`backend/app/api/v1/router.py`）

| 方法 | 路径 | 行 | 行为 |
| --- | --- | --- | --- |
| POST | `/admin/publish/build` | 700 | `question_ids` 为空 → 取 `publish_service.approved_pending_question_ids(db)`（`:255`，「审批通过且最新版本已 approved」的题目集）；仍为空 → `400 "no approved knowledge cards waiting for publish; pass question_ids explicitly"`；`impact = knowledge_aggregation_service.analyze_impact(db, question_ids)` → `publish_service.build_publish_batch(db, impact, note=..., created_by=admin.email)` |
| GET | `/admin/publish/{batch_id}/validate` | 737 | `publish_service.validate_batch(db, batch_id)`，结果落库并原样返回 |
| POST | `/admin/publish/{batch_id}/publish` | 745 | `publish_service.publish_batch(db, batch_id, validator=admin.email)` |
| POST | `/admin/publish/validate`（兼容保留） | 693 | 旧契约：`?batch_id=` → `validate_batch` |
| POST | `/admin/publish`（兼容保留） | 753 | 旧契约：`batch_id` + `validator` |

`/admin/publish/build` 回包：`batch_id, batch_no, status, note, created_by, question_ids, affected_question_count, impact`。

### 验证

```
backend> python -m pytest tests/test_task05_publish_flow.py -q
11 passed
```

覆盖：显式 `question_ids` 构建、空 ids 走审批通过集合、无已审卡→400、`GET validate` 落库 `batch.validation_json`、未校验直接发布→`ok=False/status=failed`、校验后发布→卡片 `status=published` 且 `published_by=admin.email`、旧端点兼容、空内容卡`validation_failed` 保留 errors、4 个端点无 token→401。

---

## 5. P1-4 `POST /admin/sync` 必失败修复 + 幂等增量

### 改动

- `backend/app/schemas.py` `SyncRequest` 增加 `repo_id: int | None`、`base_commit: str | None`、`head_commit: str | None`（原 `name/full_name/url/branch/role/source_dir/apply/dry_run` 不变，向后兼容）。
- `backend/app/services/sync_facade.py:15` `_resolve_repository(db, payload) -> (repo, created)`：解析顺序 `repo_id` → 精确 `full_name`/`name` 匹配 → 注册新仓库；**已存在仓库不再 400**，而是返回该行继续走增量同步。
- `backend/app/services/sync_facade.py:61` `sync(db, payload)`：统一签名（不再 6 参调 5 参），`base_commit = payload.base_commit or repo.last_sync_commit`；返回 `report.as_dict()` + `repository/repository_name/repository_created/branch/base_commit/head_commit`。
- `backend/app/services/github_service.py:122` `sync_repository(..., *, base_commit=None, head_commit=None)`：`SyncReport`（`:85`）新增 `base_commit`/`head_commit` 字段；`head_commit` 只落库（`repo.last_sync_commit`、`history.commit_sha`），**不重写工作树**，因此重复同步不会破坏 staging 目录。
- `backend/app/services/sync_diff_service.py:316-319` `record_sync_history()` 把 `base_commit`/`head_commit` 写进 `summary_json`（JSON 兜底，见 §7）。
- `backend/app/api/v1/router.py:1089` 失败路径改为显式 400（`"name, full_name, url or repo_id is required"`），不再是 `TypeError → 500`；成功且非 `dry_run` 时追加报告生成（§6）。

### 验证

```
backend> python -m pytest tests/test_task05_sync_report.py -q -k "first or second or commits or identity"
4 passed
```

- 新仓库首次同步：注册成功、导入语料、`repository_created is True`；
- 二次同步同仓库：`200`（不再 400）、`repository_created is False`、题目数不变（幂等导入）、`upload/仓库` 行数不变；
- 指定 `base_commit`/`head_commit`：响应回显两值，最新 `SyncHistory.commit_sha == head_commit`，`summary_json["base_commit"]` 保留基线；
- 无任何仓库标识：`400` 且 detail 含 `repo_id`。

---

## 6. P1-5 同步报告生成链路

### 新增 `backend/app/services/sync_report_service.py`

| 函数 | 行 | 说明 |
| --- | --- | --- |
| `resolve_out_dir()` | 40 | 目录解析优先级：显式 `out_dir` → 环境变量 `SYNC_REPORT_DIR` → 仓库 `docs/`；自动建目录 |
| `render_markdown()` | 211 | 沿用 `docs/sync-update-report-2026-12-11.md` 结构：结论摘要 → 新增 → 修改 → 归档 → 蒸馏 → 一致性/影响 → 异常 → 备注 |
| `generate_report(db, report, *, repo=None, out_dir="docs")` | 380 | 生成 `docs/sync-update-report-YYYY-MM-DD.md` + `docs/sync-report-YYYY-MM-DD.json`（同日重复追加 `-2`、`-3`…），随后调用 `publish_service.record_report()`（`:280`）落库 `update_reports`；报告中同时记录 `timing.markdown_path/json_path/sync_history_id` |
| `report_payload()` / `get_report()` | 460 / 488 | 回读：`update_reports` 无 history 外键，故按 `timing_json["sync_history_id"]` 反查，找不到再退化为 `update_reports.id`；仍在磁盘上则附带 `document`（JSON 全文） |

### 接线

- `backend/app/api/v1/router.py:1089` `POST /admin/sync`：成功后（非 `dry_run`）写入 `result["sync_history_id"]`、`result["report"]`。
- `backend/app/api/v1/router.py:635` `POST /admin/sync/apply`：`diff_repository` → `apply_diff` → `build_publish_batch` → `record_sync_history` → `generate_report`，回包新增 `report` 字段。
- `backend/app/api/v1/router.py:1122` **新增** `GET /admin/sync/report/{history_id}`：返回 `id, report_no, sync_history_id, markdown_path, json_path, repository, base_commit, head_commit, counts, distill, timing, exceptions, impact, created_at` 及 `document`；未知 id → 404。
- `backend/app/api/v1/router.py:679` `GET /admin/update-reports` 复用 `publish_service.list_reports()`（`:311`），列表结构与前端 `updateReports()` 契约一致。

### 验证

```
backend> python -m pytest tests/test_task05_sync_report.py -q
7 passed
```

覆盖：新仓库同步生成 md+json 且 `update_reports` 落库 1 行；二次同步报告追加 `-2` 编号（`len(glob("sync-update-report-*.md")) == 2`）；`dry_run` 不生成报告、`docs` 目录不被创建；`GET /admin/sync/report/{id}` 回读到 md/json 路径与 `document`；未知 id → 404；服务层同日两次调用得到 `-2.md`/`-2.json` 且 Markdown 含「新增/蒸馏/异常题目号」。

测试一律通过 `monkeypatch.setenv("SYNC_REPORT_DIR", tmp_path)` 重定向产物，**不会污染仓库 `docs/`**。

---

## 7. PARTIAL 修正

| # | 项 | 改动与位置 | 验证 |
| --- | --- | --- | --- |
| 1 | `run_pending` 的 `concurrency` 真正生效 | `distill_worker.py:235` 重写：`workers=max(1, int(concurrency or 1))`；`workers > 1 且 ≥2 个任务` 时以 `ThreadPoolExecutor`（`:306`）**并发调用模型**，主线程串行 `_apply_result()` 落库（避免 SQLite 单 Session 写竞争）；否则 `mode="serial"` 串行并注释说明；返回体新增 `concurrency`/`mode` | `test_task05_knowledge_review.py` 的 `test_run_pending_concurrency_uses_parallel_mode`：`concurrency=3` → `mode=="parallel"`、`success==3`、客户端被调用 3 次（`len(threads)==3`）；默认 `concurrency=1` → `mode=="serial"` 且计数不重复（`processed == 行数`） |
| 2 | `standard_point_id` 写标准考点编码 | `knowledge_aggregation_service.py:702` 改为 `values["standard_point_id"] = standard_point_code(db, subject=subject, point=point)`；实现 `:1050` `standard_point_code()`：**科目段**取 `KnowledgeSubject.code`（先按 `code`、再按 `name` 反查），查不到则用清洗后的 subject 文本，再不行用 `通用`；**考点段**取真实 `point.code`（若 schema 有该列），否则 `_point_sequence_code()`（`:1036-1047`，按 `KnowledgePoint.id` 在**同 subject** 内的排序生成 `KP{序号:03d}`，与中文名无关、改名不变）；最终 `f"{subject_part}.{point_part}"[:128]`（如 `数量关系.KP001`）。不依赖模型输出 | `test_standard_point_code_is_stable_and_uses_subject_prefix`：同一考点两次聚合编码一致、不以考点中文名作为编码段、形如 `*.KP\d{3}` |
| 3 | 影响分析返回 `affected_question_count` | `knowledge_aggregation_service.py:795-808` `analyze_impact()` 返回新增 `question_ids`、`qids`、`affected_question_count`，同时保留原有 `changed_question_ids`（兼容）、`items`、`point_ids`、`card_ids`、`relation_ids`、`rebuild_required`；`router.py:732` 与 `publish_service.py:138` 均以 `impact.get("affected_question_count")` 为准（缺省回退 `len(question_ids)`） | `test_task05_publish_flow.py::test_build_batch_with_explicit_question_ids` 断言 `body["affected_question_count"] == 1` 且 `body["impact"]["affected_question_count"] == 1` |
| 4 | `validate_batch` 结果 JSON 落库 | `publish_service.py:142` `batch.validation_json = result`（在返回前赋值，`db.flush()` 前）；`publish_batch` 亦把发布校验/回滚原因写回 `validation_json`（`:186`、`:242`），不再丢弃 | `test_validate_persists_result_into_batch`：重新查询 `batch.validation_json["ok"] is True`、`batch.status == "pending"`（校验不自动发布） |
| 5 | 逐卡 `db.begin_nested()` SAVEPOINT | `publish_service.py:218` 每张卡的 `card/version` 写入包在 `with db.begin_nested():` 中，单卡失败只回滚该 SAVEPOINT，其它卡继续，失败卡 id 汇总到 `validation_json["errors"]` | `test_publish_batch_requires_validation_then_publishes`（逐卡发布成功、`published_cards == 1`）与空内容卡用例（`validation_failed` 时 errors 落库） |
| 6 | `base_commit` 同步进 `SyncHistory` | `SyncHistory` 无 `base_commit`/`metadata_json` 列，按约定走 JSON 兜底：`sync_diff_service.py:316-319` 写入 `summary_json = {"diff": ..., "apply": ..., "base_commit": ..., "head_commit": ...}`；`github_service.py:219` 同步更新 `report.as_dict()` | `test_sync_records_explicit_base_and_head_commit`：`summary_json["base_commit"] == "a"*40`、`commit_sha == "b"*40` |

---

## 8. 数据库迁移说明

- **本次未新增 alembic 版本（不产生 0006）**：所有新增字段都落在既有 JSON 列或由既有列承载——
  - 同步的 `base_commit`/`head_commit` → `sync_history.summary_json`（JSON 兜底，`metadata_json` 列在 `sync_history` 上不存在）；
  - 报告的 `sync_history_id`/文件路径 → `update_reports.timing_json`；
  - `review_flags`/缺失段/Reason → `distill_tasks.output_json`；
  - 发布校验结果 → `publish_batches.validation_json`（列已存在于 0004/0005 迁移）。
- 迁移链保持可迁移（`migrations/versions/0001..0005` 未改动），在临时库上实测（不触碰本机现有库）：

```
backend> set DATABASE_URL=sqlite:///./.pytest-tmp/alembic-check.db
backend> python -m alembic upgrade head
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, Initial schema for xingce-ai.
INFO  [alembic.runtime.migration] Running upgrade 0001 -> 0002, Task-03 incremental schema for xingce-ai.
INFO  [alembic.runtime.migration] Running upgrade 0002 -> 0003, Task-04 incremental schema for xingce-ai.
INFO  [alembic.runtime.migration] Running upgrade 0003 -> 0004, Task-05 incremental schema: qid diff, distill lifecycle, review and reporting.
INFO  [alembic.runtime.migration] Running upgrade 0004 -> 0005, Task-06: reconcile alembic schema with app.models.
backend> python -m alembic current
0005 (head)
```

（临时库文件已在验证后删除。）

---

## 9. 测试结果汇总

```
backend> python -m pytest -q
148 passed, 1 skipped, 1 warning in 103.36s
（junit: tests="149" errors="0" failures="0" skipped="1"）

backend> python -m pytest -q -k task05
58 passed, 1 skipped, 90 deselected, 1 warning in 32.72s

backend> python -m pytest tests/test_task05_knowledge_review.py tests/test_task05_publish_flow.py tests/test_task05_sync_report.py
30 passed, 1 warning in 17.79s
```

- 新增 30 条用例（12 + 11 + 7），task05 子集从 28 passed/1 skipped 提升到 58 passed/1 skipped；
- 全量收集数从基线 120（119 passed + 1 skipped）变为 149，`0 failed`；差额 1 条来自工作区里其它任务并行改动（`test_api_flows.py`/`test_backend.py` 的既有未提交改动），本次未删除任何既有用例；
- 唯一 skip 仍为 `tests/test_task05_sync_diff.py` 的「真实语料未准备」用例（与本次修复无关）；
- 收尾时（仅修正本报告措辞后）再跑一次全量 `python -m pytest -q`，进程退出码 **0**（无 failed），确认无回归。

---

## 10. 仍未解决项 / 风险

1. **`ThreadPoolExecutor` 只并行模型调用，落库仍串行**：SQLite + 单 `Session` 下主线程统一 `_apply_result` 更安全，代价是「模型快、数据库慢」的场景收益有限。若后续换 Postgres，可把 `_apply_result` 也放进线程（每线程独立 Session），需要再评估。
2. **`base_commit` 目前仍存放在 `summary_json`**：前端/报表读取要走 `summary_json["base_commit"]`。若产品要求把它做成独立列（便于索引/筛选），需要新增 alembic `0006` 并回填历史行——本次按「不新增迁移」约束未做；本机现有库不能跑 alembic，届时需在临时库验证 upgrade 后交由运维执行。
3. **`sync_facade` 的真实远端刷新**：`github_service.refresh_from_remote()` 需要可访问的真实远端仓库，本地测试/离线环境走 `source_dir`，此时 `base_commit` 默认取 `repo.last_sync_commit`（首次为 `None`），报告里显示 `-`。
4. **报告编号并发**：同一天并发生成时，`_unique_paths()` 用「文件不存在」挑选编号，极端并发（两个进程同一毫秒）有极小概率撞名；单进程内已足够。若后续多 worker 部署，建议改由数据库自增序号命名。
5. **`/admin/knowledge/pending` 的 `content_preview`** 直接截取卡片正文前 120 字符（去换行），不含富文本结构；前端若需要保留段落层次，需要扩展为结构化预览。
6. **`review_required` 状态的后续动作**：修复后该状态不会被 `run_pending` 重复消费，人工处理入口仍是 `POST /admin/distill/tasks/{task_id}/retry`（或前端重新触发 reprocess）；如需要「审核后自动成功」的闭环，需另加人工确认端点（本次范围内未做）。
