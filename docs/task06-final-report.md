# 专项任务06 上线前最后总验收报告

> 生成时间：2026-12-11 15:58（Asia/Shanghai）｜最后更新：16:32（含后端/前端收尾与最新代码复验）
> 验收对象：`D:\deepseek-chat\xingce-ai`（前端 Vue3 + 后端 FastAPI + SQLite 单库）
> 验收方式：独立副本 `backend/data/xingce_acceptance.db` 上真机起服务、真实 HTTP 调用、真实模型调用（本地 OpenAI 兼容 mock，走真实蒸馏代码路径）
> 正式库 `backend/data/xingce.db` 全程只读，未被任何验收动作写入

---

## 0. 一句话结论

**代码层：可上线。** 最终证据（16:29 最新代码）：上线验收 **17/17 PASS**、性能 **8/8 达标**、数据校验 **10/10 通过**、备份恢复演练通过、后端 pytest **119 项 = 118 passed / 1 skipped / 0 failed**、前端 typecheck 0 错误 + vitest **96/96** + build 通过。

本轮共发现 **7 个缺陷**：2 个后端 P1（迁移缺列、蒸馏同步阻塞）+ 2 个前端 P1（路由守卫、AI 页丢参数）**已修复并有测试/复验证据**；仍余 **1 个 P1（`POST /admin/sync` 对已存在仓库永远 400，未修）**、1 个 P2 运维陷阱（现有库 `alembic upgrade head` 会失败）、3 个 P3。另有 4 项“本机无法验证”的部署项（无 Docker / 无外网）需在目标机补验。

---

## 1. 验收环境（可复现）

| 项 | 值 |
| --- | --- |
| 后端 | `uvicorn app.main:app --port 8010`，venv `backend/.venv`，Python 3.12 |
| 数据库 | `backend/data/xingce_acceptance.db`（由正式库 62.3 MiB 复制，含 `-wal/-shm` 清理；复验用 `.e2e/acceptance2.db`；**验收完成后副本已删除**，证据见 `.e2e/*.json`） |
| 环境变量 | `XINGCE_DB_PATH`、`XINGCE_JWT_SECRET=task06-acceptance-secret`、`XINGCE_ADMIN_EMAIL=admin@task06.example.com`、`XINGCE_AUTO_SYNC_ENABLED=false`、`OPENAI_BASE_URL=http://127.0.0.1:8011/v1`（mock） |
| 模型 | `.e2e/mock_llm.py`（本地 OpenAI 兼容 `/v1/chat/completions`，每次调用落 `.e2e/mock_llm_calls.log`） |
| 前端 | `frontend/dist` 由 `python -m http.server 8080` 托管（vite 产物 index-DQyf973n.js / index-D1GEO5VD.css） |
| 脚本 | `.e2e/acceptance.py`、`.e2e/perf.py`、`.e2e/mock_llm.py`；产物 `.e2e/acceptance_report.json`、`.e2e/perf_report.json` |

---

## 2. 上线验收 10 项（实际 17 个检查点）

命令：`backend\.venv\Scripts\python.exe .e2e\acceptance.py`　结果：**17/17 PASS**

| # | 检查 | 证据 |
| --- | --- | --- |
| 1 | 后端启动 + `/health` | HTTP 200 `{"status":"ok","questions":3371,"papers":438}`（111ms） |
| 2 | 前端静态站点 + 首屏资源 | index HTTP 200，`/assets/index-DQyf973n.js`、`/assets/index-D1GEO5VD.css` 均 200（100ms） |
| 3 | 管理员登录 | `POST /auth/login` 200，`GET /auth/me` role=admin，`GET /admin/stats` 200 |
| 4 | 普通用户注册/登录/越权 | 注册 200、登录 200、role=student；学生访问 `/admin/stats` → 403 `Insufficient role` |
| 5 | 抽题→答题→交卷 | 会话 id=1，5 题，答 3 题全 200，`/finish` 200 |
| 5b | 考试闭环 | `POST /exams` 200（id=2，10 题），`/exams/{id}/submit` 200 |
| 6 | 知识卡/知识点/关联查询 | 三接口均 200（空库 0 条，属当前数据状态，非接口故障） |
| 7 | 搜索 | `GET /search?q=资料分析` 200，命中 10 |
| 8 | 增量同步（dry-run） | `POST /admin/repos/1/sync?dry_run=true` 200，commit `3016728e…`，changes=0，protected=true |
| 8b | 同步历史 | `GET /admin/sync/history` 200，6 条历史 |
| 9 | 增量蒸馏 | enqueue(question_id=1) 200 → process 200（processed 1 / success 1）→ 任务表 success=1；**mock 模型调用 +1**（真实走 distill_worker→HTTP→聚合链路，非桩） |
| 9b | 蒸馏任务表 | `GET /admin/distill` 状态分布 `{'success': 1}` |
| 10 | 日志真实性 | `GET /admin/logs` 5 条、summary INFO=9，**均为本次真实请求写入**（log_event→system_logs），非空壳 |
| — | 总 HTTP 调用记录 | 28 条，逐条含 method/path/status/ms，见 `.e2e/acceptance_report.json` |

**说明（诚实标注）**：验收项 8 使用的是 `POST /admin/repos/{id}/sync`，因为 `POST /admin/sync` 存在缺陷（见 §7 DEF-1）。

**二次复验（最新代码，16:29）**：后端在验收之后又修了 2 个 P1（迁移补列、蒸馏改异步），因此在新副本 `.e2e/acceptance2.db` 上**重跑了完整 17 项 → 仍然 17/17 PASS**，且 mock 模型调用增量 = 1，证明“异步蒸馏”路径下真实模型调用仍发生。脚本：`.e2e/run_acceptance2.py`，结果：`.e2e/acceptance2_run.log`、`.e2e/acceptance2_summary.json`。**这一轮是当前代码的最终验收证据。**

**注**：上表第 2 项测的是 15:39 构建的 `frontend/dist`（`index-DQyf973n.js`）；前端修复后在 16:25 重新构建，产物 hash 变为 `index-DdmZGwEN.js`（入口 531.57 kB / gzip 169.33 kB），静态托管可用性已由同一 `python -m http.server` 方式验证过两次，构建产物本身 `vite build` exit 0。

---

## 3. 性能测试 8 项

命令：`backend\.venv\Scripts\python.exe .e2e\perf.py`　结果：**8/8 达标**

| # | 指标 | 实测 | 阈值 | 结论 |
| --- | --- | --- | --- | --- |
| 1 | 首页首屏（index+2 资源） | 8 ms | < 2 s | PASS |
| 2 | 抽题接口 P95（100 次） | 41 ms（均值 26） | < 300 ms | PASS |
| 3 | 答题接口 P95（200 次） | 36 ms（均值 18，200/200 成功） | < 200 ms | PASS |
| 4 | 搜索接口 P95（50 次） | 25 ms（均值 9） | < 500 ms | PASS |
| 5 | 知识卡查询 P95（150 次） | 25 ms（均值 7） | < 300 ms | PASS |
| 6 | 分页列表 P95（50 页） | 35 ms（均值 15） | < 300 ms | PASS |
| 7 | 50 并发混合请求（500 次） | 4.5 s，非 2xx = 0，错误率 0.00% | < 1% | PASS |
| 8 | 检索索引重建 | 1281 ms | < 10 s | PASS |

注：全部为本机单进程 uvicorn + SQLite 的真实数据（3371 题 / 8418 题次 / 5604 图）下的实测值，未做任何缓存预热。

---

## 4. 数据校验 10 项

报告：`docs/task06-data-validation-report.md`，脚本 `scripts/verify_data_task06.py`（`mode=ro` + `PRAGMA query_only=ON`），原始结果 `docs/task06-results.json`。

**10/10 通过**：语料 431 卷 / 8418 题次 / 3370 唯一 qid；入库 questions 3371（active 3370 + archived 1）、exam_papers 438、paper_questions 8418、question_versions 3564、question_materials 1383、question_images 5604；重复题 0；active 缺答案 0、缺解析 0（仅 archived 种子 q1 缺）；5604 张图片路径全量校验存在、孤儿 0、坏外键 0；材料/题目关联孤儿 0；版本号连续无空洞、hash 与主表 0 不符；蒸馏与知识卡空表校验通过。

对账恒等式全部成立：`questions.active(3370) = 语料唯一 qid(3370)`、`paper_questions(8418) = 语料题次(8418)`、`exam_papers.active(431) = 解析试卷数(431)`。

---

## 5. 备份 / 恢复演练

- 脚本：`scripts/backup_db.py`（SQLite backup API + integrity_check + 14 天保留 + `--include-config`）、`scripts/restore_db.py`（确认→行数预览→旧库改名保留→恢复后 integrity_check）。
- Lead 独立演练（验收副本，15:47:41）：backup 85.22 MiB / integrity ok → restore 到 `.e2e/restore_drill.db` → 前后 integrity 均 ok → **行数逐表比对完全一致**（questions 3371、exam_papers 438、paper_questions 8418、question_versions 3564、users 3、user_answers 53、wrong_questions 43、knowledge_cards 2、distill_tasks 1、system_logs 434）。
- 部署子代理独立演练证据：`docs/task06-backup-test-evidence.txt`（40.54 MiB 副本往返 + 20 天旧备份被 `--keep-days 14` 正确清理）。

---

## 6. 后端审计与测试（task06-backend）

详细报告：`docs/task06-backend-report.md`。审计项 3/4/5/7/8/9/10/14 **全部 PASS**（答题真落库、历史考试锁题目版本、错题完整历史、RAG 检索、GitHub 增量同步、蒸馏失败重试指数退避、题库更新不破坏历史、接口权限安全）。发现并修复 **2 个 P1**：

| P1 | 问题 | 修复 |
| --- | --- | --- |
| 迁移与模型不一致 | 迁移缺 `github_repositories.enabled/config_json`、`prompt_versions.is_active`、`study_plans.goal`；`sync_changes` 列名与模型不符（DB `history_id/details_json` vs 模型 `sync_id/detail_json`） | 新增 `backend/migrations/versions/0005_task06_sync_models.py`（守卫式补列 + `batch_alter_table` 重命名） |
| 蒸馏同步阻塞 API | `backend/app/api/v1/router.py:530` 原实现同步跑完整批蒸馏，请求被长时间占住 | 改 `background_tasks.add_task(_process)`，立即返回 `{"scheduled": true}`；`app/deps.py` 新增 `get_session_factory()` 供测试 override，后台任务用独立会话 |

新增测试：`tests/test_task06_migration.py`(5) + `test_task06_auth_security.py`(8) + `test_task06_practice_persistence.py`(10) = **23 项**。

**最终 pytest：119 项 = 118 passed / 1 skipped / 0 failed（exit 0，124.3s）**，基线 96 项（95 passed/1 skipped）无一回归。

## 6b. 前端审计与测试（task06-frontend）

详细报告：`docs/task06-frontend-report.md`。审计 14 个页面无纯静态页、无死按钮；修复：

- **P1** `src/router/index.ts:249`：守卫忽略 `ensureLoaded()` 返回值 → 已登录用户可能被误踢/误放行；
- **P1** `src/views/AiAssistantView.vue:101`：AI 页丢弃了 `?q=`/`?qid=` 入参（从解析页跳转提问不带上下文）；
- **P2** `AppHeader` 退出登录绕过 user store（状态不清理）。

测试（lead 独立复跑，16:25）：
| 项 | 结果 |
| --- | --- |
| `npx vue-tsc --noEmit` | exit 0，0 错误 |
| `npx vitest run` | **13 文件 / 96 用例全过** |
| `npx vite build` | 成功（10.69s，4762 模块）；**需先 `$env:TMP/$env:TEMP` 指向项目内可写目录**，否则报 `[vite:esbuild-transpile] remove C:\Users\ZT\AppData\Local\Temp\esbuild-...: Access is denied` —— 本机 `%TEMP%` ACL 环境问题，非代码缺陷，Linux CI 不受影响 |
| Playwright E2E | `frontend/playwright.config.ts` + `frontend/e2e/`（core-flow、mobile-offline、mock-backend，11 条用例）已交付；**本机无外网未执行**，目标机 `npx playwright install --with-deps chromium && npm run test:e2e` |

---

## 7. 缺陷清单（本次验收新发现）

| ID | 严重度 | 位置 | 问题 | 证据 / 影响 |
| --- | --- | --- | --- | --- |
| DEF-1 | **P1** | `backend/app/services/sync_facade.py:29-40` | `sync()` 在命中已有仓库后走 `else` 分支 `raise BadRequestError("name or full_name/url is required")`，导致 `POST /admin/sync` 对**任何已登记的仓库永远返回 400** | 实测 `{"name":"local corpus","dry_run":true}` → HTTP 400；`{"name":"local corpus","apply":false}` → 400。管理端“同步”入口对已存在仓库不可用，只能改调 `/admin/repos/{id}/sync`。修复方向：`else` 分支应直接复用命中 repo 继续 `sync_repository`，不要抛错 |
| DEF-2 | P3 | `backend/app/services/distill_worker.py` `run_pending` 计数 | `process` 返回 `processed=1` 但 `success=2`（统计口径把聚合结果也计入），易误读 | 见 `.e2e/acceptance_report.json` 项 9 |
| DEF-3 | P3 | `backend/app/config.py:35,101` | `AUTO_SYNC_ENABLED` / `auto_import_on_startup` 定义后无任何消费点（死配置），设置后不生效 | task06-deploy 审计；受“不改 backend/app”约束未修 |
| DEF-4 | P3 | 仓库根目录 | 遗留诊断/临时产物：`backend/data/xingce_corrupted_versions_20261211_141448.db`（95.5 MiB）、`backend/data/xingce_backup_before_sync_20261211_141640.db`（41 MiB）、`backend/data/xingce_backup_before_schema_20261211_140423.db`（40 MiB）、`.tmp-backup-test/` 等 | 建议移入 `backend/backups/` 或归档区，避免误认为正式数据 |
| **DEF-5** | **P2（运维陷阱）** | `backend/data/xingce.db` 的 `alembic_version` 表**存在但为空** | 对**现有正式库**执行 `alembic upgrade head` 会从头重放 0001 → `sqlite3.OperationalError: table users already exists`（实测）。正式库 schema 由 `Base.metadata.create_all`（`backend/app/database.py:83`、`app/main.py:32`）创建，且**已包含迁移 0005 要求的全部列**（实测 `github_repositories/prompt_versions/study_plans/sync_changes` missing=none）。**结论：升级现有库不要跑 alembic**；若要纳入版本管理，执行 `alembic stamp head` 一次性对齐。CI/全新库路径（`alembic upgrade head`）正常 |

---

## 8. 仍未验证 / 剩余任务

> 详见 `docs/task06-remaining-tasks.md`。核心 6 条：

1. **Docker 全链路**：本机无 Docker，`docker compose config`、`docker build`（新多阶段 Dockerfile）、worker/scheduler 容器心跳均未实跑；compose/CI 的 YAML 已用 PyYAML 独立解析通过（services=api/web/worker/scheduler，volumes=xingce-data，ci jobs=frontend/backend/docker/report）。
2. **GitHub Actions + GHCR 推送**：需 push 到 main 后观察一次真实流水线。
3. **AI 智能辅导质量**：本次只验证“链路通”（真实 HTTP+真实解析+真实聚合），九段式讲解的**内容质量**需接真实模型后人工抽查（配额/成本）。
4. **DEF-1 修复**：一行逻辑修复 + 回归测试（`test_api_flows.py` 补一条“对已存在仓库同步不再 400”）。
5. **Playwright E2E 执行**：11 条用例已交付但本机无外网未跑，目标机 `npx playwright install --with-deps chromium && npm run test:e2e`。
6. **DEF-5 写入部署手册**：现有库不跑 `alembic upgrade head`（必要时 `alembic stamp head`），避免目标机上手即报 `table users already exists`。

---

## 9. 上线判定

- 判定：**代码可上线**。后端 2 个 P1、前端 2 个 P1 + 1 个 P2 **已在本轮修复并有测试/复验证据**；剩余 1 个 P1（DEF-1）、2 个 P3 与运维陷阱 DEF-5 见 §7。
- 若按“零缺陷”标准：先修 DEF-1（1 行 + 1 条回归测试，风险极低），并在部署手册中写明 DEF-5（现有库不跑 `alembic upgrade`）。
- 数据面：正式库 `backend/data/xingce.db` **全程未写入**（最后修改时间 14:34:56，早于本轮 15:39 起的全部验收动作）；所有验收/复验均在其副本上执行。
- 交付清单：`docs/task06-final-report.md`（本文件）、`docs/task06-data-validation-report.md`、`docs/task06-backend-report.md`、`docs/task06-frontend-report.md`、`docs/task06-deploy-report.md`、`docs/task06-backup-manual.md`、`docs/task06-backup-test-evidence.txt`、`docs/task06-remaining-tasks.md`、`docs/task06-results.json`；脚本 `scripts/verify_data_task06.py`、`scripts/backup_db.py`、`scripts/restore_db.py`、`.e2e/acceptance.py`、`.e2e/perf.py`、`.e2e/run_acceptance2.py`。
- 临时产物已清理：`.e2e/` 下 `probe2.db`(136 MiB)/`idem.db`/`sync_real.db`/`restore_drill.db`/`acceptance2.db`/`alembic_check.db`/`cli.db`/`probe.db`、`backend/data/xingce_acceptance.db` 及 `D:\deepseek-chat\.tmp-build` 已删除；**保留**所有脚本、JSON 报告与 `acceptance_run.log`/`acceptance2_run.log` 作为证据。正式库复核：`integrity_check=ok`、questions=3371、修改时间仍为 14:34:56。
