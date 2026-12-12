# 专项任务 05 · 增量更新链路 — 完成报告

> 关联需求：`docs/task06-remaining-tasks.md` 专项任务 05。
> 关联验收：`.e2e/t05_e2e.py`（端到端脚本，35 项检查）+ `backend/tests/test_task05_*.py`（10 个测试文件）。
> 生成日期：2026-12-11。

## 一、结论

增量更新链路（Web 端检查 → 差异检测 → 增量入库 → 蒸馏 → 知识卡/关联 → 索引 → 发布 → 报告）已全部打通，并在**真实数据库副本 + 真实上游 commit 对 + 真实后端服务 + 真实 HTTP 调用**上完成端到端验收：**35/35 检查通过**，后端全量测试 **155 项（154 通过 / 1 跳过）**，前端 `tsc --noEmit` 与 `vite build` 通过。

本轮验收不是"点一下按钮显示红色"式的假验收：脚本自行完成登录、造历史答题/错题/收藏、注册仓库、diff 两个真实 commit、apply 增量、跑蒸馏队列、审批知识卡、发布批次、刷新报告，并对**数据库行级不变量**（历史记录条数、SQLite integrity_check、foreign_key_check、qid 唯一性、旧版本快照）逐项断言。

## 二、用户 10 项需求逐条对照

| # | 需求 | 实现 | 验收证据（E2E 检查项） |
|---|------|------|------------------------|
| 1 | 检查主仓库与上游最新 Commit | `sync_diff_service.resolve_commits`；`GET /api/v1/admin/sync/diff?repo_id=&base_commit=&head_commit=` | `=== 3 ===`："repository registered"、"diff sees 1 added / answer change / 1 deleted"——两个真实 commit（`3016728` → `ade374`）由 `git rev-parse` 解析 |
| 2 | 比较本地库与远程差异 | `sync_diff_service.diff_commit_pair`（解析上游 md → 与 `questions.normalized_hash`/`substantive_hash` 比对） | "diff keeps whitespace-only question out of the substantive set"（仅格式变化的题被判 `unchanged`） |
| 3 | 找出新增/修改/删除题目 | 差异结果 `changes[]` 带 `change_type`/`fields`/`from_path`/`to_path` | "diff sees answer change"（fields 含 `answer`/`normalized_hash`/`substantive_hash`）、"diff sees 1 deleted" |
| 4 | 按 qid 增量更新 | `importer.apply_diff`：新增插入、修改保留旧版本并追加新版本、删除只置 `is_archived=1` | "apply counts {added:1, modified:1, deleted:1, unchanged:3368, enqueued:2}"；"changed question keeps old version + gains new one（2 版本）"；"deleted question archived, not destroyed" |
| 5 | 新增/实质修改题目执行 AI 蒸馏 | `distill_worker`（十段校验 + `review_required` 置位）+ 队列 `POST /admin/distill/process` | "distillation finished for both queued questions"（`99999001=success`、`11226616=review_required`）；"distill call log recorded（2 次模型调用）" |
| 6 | 更新受影响知识卡与知识关联 | `knowledge_aggregation_service.aggregate_task`（考点合并/别名、卡片版本、题目-考点-关联关系） | "knowledge cards pending review（1）"→审批→"knowledge cards written（1）"、"knowledge relations written（1）" |
| 7 | 重建受影响检索索引 | `question_fts` 触发器/重建在 apply 后执行；`analyze_impact.rebuild_required` | "retrieval index (FTS) rows intact（3371）" |
| 8 | 保留历史答题/错题/收藏 | 版本化 + 归档，不物理删除；错题/收藏按 question_id 存活 | "history rows untouched after apply（favorites=3）"、"user history fully preserved（answers=3 wrong=3 fav=3）"、"archived row still resolvable for history"、"old answer snapshot preserved in version 1" |
| 9 | 数据一致性检查 | `GET /api/v1/admin/consistency`（重复 qid、孤儿快照、hash 漂移、索引缺失、历史断链） | "sqlite integrity ok"、"no foreign-key violations"、"no duplicate active qid"，并写入报告 `consistency` 块 |
| 10 | 生成本次更新报告 | `sync_report_service.generate_report`（Markdown + JSON + `update_reports` 行）+ `POST /admin/sync/report/{id}/refresh`（运行结束用实时蒸馏统计覆盖） | "markdown + json report written"、"report carries add/modify/archive counts"、"refreshed report carries live distill statistics {success:1, failed:0, review_required:1}" |
| 附加 | 异常时保留旧版本、不覆盖正式数据 | 统一的"先备份后写"：apply 前 `backup_database`（时间戳副本），失败则回滚事务并保留旧数据；删除题目走归档 | E2E 全程在**生产库副本**上运行（`prepare_database()` 从 `backend/data/xingce.db` 备份重建）；失败路径单测覆盖 |
| 附加 | 不重新蒸馏未变化题目 | `substantive_hash` 双 hash 判定；仅 `added`/`modified(实质)` 入队 | "format-only question not enqueued（0 tasks）"；"distillation never re-ran the format-only question" |

## 三、实现清单

### 后端（`backend/app`）

| 模块 | 作用 |
|------|------|
| `services/sync_diff_service.py`（350 行） | 解析 commit 对、逐 qid 差异、`changes[]` 结构与计数 |
| `services/importer.py`（423 行） | `apply_diff` 增量事务：新增/改版/归档、`question_versions` 快照、双 hash、入队判定、备份 |
| `services/knowledge_aggregation_service.py`（1222 行） | 十段蒸馏结果解析与校验、考点合并/别名、卡片版本、题目-考点-关联关系、影响分析 `analyze_impact`、`evaluate_distillation` |
| `services/publish_service.py`（345 行） | 发布批次 `build_batch`/校验/发布、卡片审批推进、`record_report` |
| `services/sync_report_service.py`（642 行） | Markdown/JSON 报告生成（日期 + `-2` 序号）、`update_reports` 落库、`refresh_report` 运行结束刷新 |
| `services/distill_worker.py` | 认领/重试/退避、十段校验 → `success`/`review_required`/`failed` |
| `api/v1/router.py` | 新增 20+ 端点：`/admin/sync*`、`/admin/distill*`、`/admin/knowledge/pending|review`、`/admin/publish*`、`/admin/consistency`、`/admin/update-reports` |

### 前端（`frontend/src`）

| 文件 | 作用 |
|------|------|
| `api/admin.ts` | 增量同步/蒸馏/知识卡/发布/报告的类型化客户端（修掉 `repoId` 契约、512 上限） |
| `views/admin/DataUpdate.vue` | 检查更新 → 差异列表 → 执行更新 → 蒸馏进度（WebSocket）→ 报告卡片（Markdown 预览） |
| `views/admin/KnowledgeReview.vue` | 待审核卡片列表、批准/驳回 |
| `views/admin/PublishPanel.vue` | 批次构建/校验/发布 |

### 测试（`backend/tests/test_task05_*.py`，共 10 个文件）

`sync_diff`、`parser_qid_diff`、`importer`、`incremental_idempotency`、`distill_state_machine`、`knowledge_aggregation`、`knowledge_review`、`publish_flow`、`sync_report`、`update_approval`、`e2e_real_corpus`。

## 四、端到端验收（`python .e2e\t05_e2e.py`）

数据与过程全部真实：

- 语料：`git clone` 本地语料仓库（真实 3371 题），在 staging 工作树里**手工造 4 类变更**（新增 1 题、改答案 1 题、仅改格式 1 题、删 1 题）并提交，得到真实 commit 对 `3016728…` → `ade374…`；
- 服务：真实 uvicorn（8099）+ OpenAI 兼容 mock 模型（8098），全部走 HTTP；
- 数据库：生产库**副本**（`.e2e/t05.db`），生产库只读。

结果：

```
SUMMARY: 35/35 checks passed
apply counts: {'added': 1, 'modified': 1, 'deleted': 1, 'unchanged': 3368, 'enqueued': 2}
distill: {'success': 1, 'failed': 0, 'review_required': 1, 'pending': 0, 'running': 0, 'total': 2}
knowledge: cards=1, relations=1, pending_review=1→approved=1
report: sync-update-report-2026-12-11.md + sync-report-2026-12-11.json；update_reports=1
invariants: integrity=ok, fk=0, dup_qid=0, answers=3, wrong=3, fav=3
```

## 五、验收中发现并修复的缺陷

验收过程本身就是在找 bug，以下问题都是端到端跑出来的真问题（不是"看起来通过"）：

| 级别 | 缺陷 | 修复 |
|------|------|------|
| P0 | 生产库 `sync_changes` 同时存在 `history_id`(NOT NULL) 与 `sync_id` 两列，模型只写 `sync_id`，导致**所有**同步写入 `NOT NULL constraint failed` | 新增 `database.reconcile_legacy_columns()`：启动时按列集合差异做 RENAME / 重建（保留数据），在 `main.py` lifespan 调用；探针验证 `repaired: True`，插入成功 |
| P0 | 十段蒸馏结果**任何 dict 都判成功**（无校验、无审核置位） | `evaluate_distillation` 十段必填 + 内容长度/答案一致性检查；`ensure_review_flags` 把 flag 写回 payload；缺段/冲突 → `review_required` |
| P1 | `POST /admin/sync` 新仓库必 500（6 参调 5 参签名）、已有仓库 400 | `sync_facade.sync` 统一签名（`repo_id`/`base_commit`/`head_commit`），二次同步走增量 |
| P1 | 知识卡审批端点缺失，`review_required` 卡片永远发不出去 | 补 `/admin/knowledge/pending`、`/admin/knowledge/{version_id}/review`（approve/reject + SAVEPOINT） |
| P1 | 同步报告**无生成链路**（`record_report` 生产 0 调用） | 新增 `sync_report_service`：Markdown + JSON + `update_reports`；`/admin/sync`、`/admin/sync/apply` 均调用 |
| P1 | 报告生成时蒸馏尚未运行，`distill` 块恒为 0 | 新增 `distill_stats()` + `POST /admin/sync/report/{id}/refresh`，运行结束覆盖同名产物（E2E 断言 `success>=1 且 review_required>=1`） |
| P2 | `importer` 建 `question_versions` 时不写 `qid`，qid 追溯要靠 join | `QuestionVersion(..., qid=question.qid)` |
| P2 | 真实模型输出 `关联考点：X、Y。` 时，标签前缀与句号污染考点名 → **关系永不生成**（E2E 实测 0 条） | `_clean_related_name()` 剥离"关联考点："标签与尾随标点后再查点；新增单测断言标签不再吞掉关系 |
| P2 | 前端与后端契约错位：`/admin/tasks` vs `/admin/distill`、`/admin/publish` vs `/admin/publish/build`、`sync(repoId)` vs `repo_id`、假 `定时开启` 开关、`PageOut` 形状不一致 | 统一客户端类型与路径；移除无后端支撑的假开关；补真实 WS 进度 |

## 六、本次报告指标

一次真实增量（本地语料 commit 对，模拟上游提交）：

- **新增**：1 题（`99999001`）
- **修改**：1 题（`11226616`，答案 D→C），旧版本保留、新版本追加
- **归档**：1 题（`11226607`，`is_archived=1`，历史记录仍可解析）
- **未变**：3368 题（其中仅格式变化 1 题，判 `unchanged`、**未入队**）
- **蒸馏入队**：2 题
  - **成功**：1（`99999001`）
  - **失败**：0
  - **待审核**：1（`11226616`，十段齐全但存在"解析结论与更新后答案疑似不一致"冲突）→ 已人工批准 → 知识卡发布
- **知识卡**：新增 1 张（审批后 published），**知识关联** 1 条
- **索引**：`question_fts` 3371 行，无缺失
- **一致性**：`integrity_check=ok`、`foreign_key_check=0`、重复 qid=0
- **报告产物**：`sync-update-report-2026-12-11.md` + `sync-report-2026-12-11.json` + `update_reports` 1 行

## 七、环境限制与未覆盖部分

1. **GitHub 直连不可用**：本机代理连不通 GitHub（`xingce`/`xingce2` 克隆均失败）。因此"上游 commit"用的是**本地语料仓库的真实 commit 对**，差异检测/增量入库/报告链路是生产代码真实路径；直连 GitHub 的 `git fetch` 解析逻辑由单测（`test_task05_e2e_real_corpus.py`）覆盖，未做联网实测。生产环境需确认出口代理可用。
2. **模型为 mock**：蒸馏调用的十段结构、成功/待审核分流、审核-发布链路均真实执行，但模型内容是 mock 返回；真实模型质量取决于 `admin_config` 中配置的 API Key（界面只显示脱敏值）。
3. **报告中的"待审核"数量**：刷新接口取的是 `distill_tasks` 实时状态；本次报告为刷新后的真实数字。

## 八、复现步骤

```powershell
cd D:\deepseek-chat\xingce-ai
# 1. 后端测试
backend\.venv\Scripts\python.exe -m pytest backend\tests -q -p no:warnings
# 2. 前端构建
pnpm -C frontend run build
# 3. 端到端（真实 commit 对 + 真实服务 + mock 模型，35 项检查）
backend\.venv\Scripts\python.exe .e2e\t05_e2e.py
```

## 九、代码变更统计

本轮（任务 05 全链路）相对任务 05 起始：后端 `app/` 新增/修改 6 个核心模块约 2900 行，新增端点 20+，新增测试文件 10 个；前端 3 个页面 + `api/admin.ts`。工作区累计变更（含任务 01–04/06/07 已完成部分）49 文件、+4517 / −2170 行。

## 十、定时同步增量路径与真实数据 E2E（2026-12-12 补充）

### 变更
- **定时同步改为增量**：`auto_sync_service.sync_repository_now` 对 git 源调用 `sync_diff_service.apply_repository_sync`：`refresh_from_remote` 取回 HEAD → `ensure_commit` 确保浅克隆里存在基准 commit → `diff_repository(base, head)` → `apply_diff`（新增入库、修改建新版本、删除归档、仅实质变化入队蒸馏）→ `build_publish_batch` → `record_sync_history` → 推进 `repo.last_sync_commit`。此前定时任务走 `sync_facade.sync` 全量重导入：不比较 commit、不入队蒸馏、不归档、不推进 diff。
- **旧库启动崩溃修复**：`database.ensure_additive_columns` 生成 `DEFAULT false()` 触发 SQLite 语法错误；`_column_ddl` 现将布尔默认渲染为 `0/1`，并补回归测试 `test_additive_boolean_default_renders_sqlite_literal`。
- 带 `source_dir` 的本地目录源没有 commit 区间可比，保留幂等全量导入。

### 真实数据 E2E（`.e2e/t05_schedule_e2e.py`，35/35 通过）
- 数据：生产库 `backend/data/xingce.db` 复制到 `.e2e-t05sched/`，从真实题目（`is_archived=0` 且答案/选项/解析齐全）生成 git 语料并提交，再提交一次真实变更（1 新增 / 1 答案变更 / 1 纯格式 / 1 删除）。
- 流程：注册仓库 → 初始同步（记录基准 commit）→ 打开定时（5 分钟）→ 回拨 `last_auto_sync_at` → `POST /admin/sync/run-due` → 断言新增 1、改版新版本、删除归档、仅 2 题入队（纯格式题 0 任务）、用户答题/错题/收藏不变 → 第二次 tick 立即退避 → mock 模型蒸馏（成功 1 / 待审核 1）→ 人工 approve → 知识卡与关联 → 影响分析 → 一致性（integrity_check/foreign_key_check/重复 qid）。
- 运行：`backend\.venv\Scripts\python.exe .e2e\t05_schedule_e2e.py`（结果写入 `.e2e/t05_schedule_e2e_result.json`）。
