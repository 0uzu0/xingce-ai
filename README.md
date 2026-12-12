# 行测 AI 学习平台（xingce-ai）

[![CI](https://github.com/0uzu0/xingce-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/0uzu0/xingce-ai/actions/workflows/ci.yml)
[![Release](https://github.com/0uzu0/xingce-ai/actions/workflows/release.yml/badge.svg)](https://github.com/0uzu0/xingce-ai/releases)

本地个人学习平台：FastAPI + SQLAlchemy 2.x + Alembic 后端，Vue 3 + Vite 前端，SQLite 持久化（可平滑迁移 PostgreSQL）。题库同步、题目版本、知识卡、答题/错题/收藏与审计日志共用一套结构化 schema；仓库不包含题库正文、图片或答题样例数据。

## 部署（NAS / Docker）
镜像由 GitHub Actions 在打 tag 时构建并推送到 GHCR，NAS 只拉取：

```bash
cd deploy
cp .env.example .env            # 改 XINGCE_SECRET_KEY、XINGCE_ADMIN_EMAIL/PASSWORD
docker compose pull
docker compose up -d            # 网页 http://<NAS-IP>:8080
```

绿联 NAS（UGOS Pro）逐步说明见 [docs/deploy-ugreen.md](docs/deploy-ugreen.md)；
无 GHCR 访问时可 `docker compose -f docker-compose.yml -f docker-compose.build.yml up -d --build`。
发布：`git tag v0.1.0 && git push origin v0.1.0` → Release 页产出镜像与离线包。


## 目录
- `backend/app`：应用包（配置、数据库、模型、API、服务）。同步链路集中在 `services/sync_facade.py`、`sync_diff_service.py`、`importer.py`、`distill_worker.py`、`knowledge_aggregation_service.py`、`publish_service.py`、`sync_report_service.py`。
- `backend/migrations`：Alembic 环境与 5 个迁移（`0001_initial` → `0005_task06_sync_models`），`alembic upgrade head` 与 `app.models` 逐列一致。
- `backend/tests`：pytest 用例 23 个文件 / 155 项（认证、导入幂等、qid 差异、蒸馏状态机、知识聚合与审核、发布批次、同步报告、答题/考试/错题/收藏、历史保留、迁移一致性）。
- `frontend`：Vue 3 + Vite 前端（36 个视图、25 个组件、14 个 vitest 用例文件 / 129 项）；`frontend/nginx.conf` 负责 SPA 路由与 `/api` 反向代理。
- `deploy`：Docker Compose（GHCR 镜像）、本地构建 override 与环境示例（api healthcheck + web 依赖健康后启动）。
- `docs`：`deployment.md`（部署）、`deploy-ugreen.md`（绿联 NAS）、`api.md`（接口契约）、`ui-spec.md`（前端设计规范）、`design/`（架构图与页面原型）、`task0*-*report.md`（各专项任务验收报告）。
- `scripts`：`verify_e2e.py`（真实题库导入 + 全接口冒烟）、`sync_corpus.py`、`upgrade_db.py`、`backup_db.py` / `restore_db.py`、`verify_data_task06.py`。
- `.e2e`：可复现的验收脚本与运行报告（`t05_e2e.py`、`acceptance.py`、`perf.py`、`mock_llm.py` 及对应 `*.json` / `*.log`）。数据库副本与临时探针不入库。

## 本地启动
```bash
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

前端开发：
```bash
cd frontend
npm ci
npm run dev
```

题库来源：默认读取 `XINGCE_SOURCE_PATH`（未设置时回退到仓库内 `data/source/xingcezhenti`）。本地开发可用目录联接指向已有题库，避免复制正文：
```powershell
New-Item -ItemType Junction -Path data\source\xingcezhenti -Target <已有题库目录>
```

## 验收
```powershell
# 端到端：导入 → 幂等复导入 → 一致性 → FTS/LIKE 检索 → HTTP 全流程 → 历史保留
backend\.venv\Scripts\python.exe scripts\verify_e2e.py

# 单元/集成测试（157 项，无题库语料时也可跑；1 项语料相关用例自动跳过）
cd backend; .venv\Scripts\python.exe -m pytest -q
```

最近一次全量校验（2026-12-12，当前 `main`）：后端 `pytest` **157 项（156 通过 / 1 跳过）**，前端 `tsc --noEmit` 通过、`vitest run` **129/129**、`vite build` 通过，`alembic upgrade head` 在空库上顺序执行 6 个迁移无错。

最近一次实测（真实题库 `xingcezhenti`，上游 `main` = `3016728e6f8e07e335904b849435f2f116893e48`）：
- 导入：437 套试卷、3370 道题、8418 条题目出现记录、3564 个版本快照、294 个材料块、5604 张图片；二次导入 `0 added / 0 modified`。
- 一致性：`unique_qid=3370`、`empty_answer=0`、`orphan_paper_questions=0`。
- 检索：`下列说法` 走 FTS5 trigram（5 命中），`逻辑` 走 LIKE 回退（5 命中）。
- 同步：`POST /api/v1/admin/repos` 注册仓库后 `POST /api/v1/admin/repos/{id}/sync` 会用 `git clone --depth 1` 落到 `XINGCE_GITHUB_STAGING_PATH/<owner__repo>`，再次同步走 `git fetch` + `reset --hard FETCH_HEAD`，并把 commit sha 记入 `github_repositories.last_sync_commit`；本次实测首次同步导入 3370 题，第二次同步 commit 未变、`added=0 / modified=0`。
- 流程：注册登录、练习自动保存/交卷、考试报告、错题本（答错自动入册）、收藏、统计、本地 AI 讲解、管理员统计与索引重建、复导入后学习历史保留，全部通过。

## 题库增量更新链路
`POST /api/v1/admin/sync`（diff → apply）→ 蒸馏队列（`distill_worker`）→ 知识聚合/关联 → 审核 → 发布批次 → 报告。实测一次真实增量（`.e2e/t05_e2e.py`，35 项检查全通过）：

| 阶段 | 结果 |
| --- | --- |
| 差异检测 | 按 qid + 内容双 hash 比对：新增 1 / 修改 1（答案 D→C，旧版本保留并追加新版本）/ 删除 1（置 `is_archived`）/ 未变 3368（其中 1 题仅格式变化 → 判 `unchanged`，不入队） |
| 蒸馏 | 入队 2；成功 1；失败 0；待审核 1（十段齐全但与更新后答案不一致）→ 人工批准后发布 |
| 知识层 | 新增知识卡 1 张、知识关联 1 条；`question_fts` 3371 行无缺失 |
| 一致性 | `integrity_check=ok`、`foreign_key_check=0`、重复 qid=0；历史答题/错题/收藏 3/3/3 全程未变 |
| 报告 | `docs/sync-update-report-<date>.md` + `docs/sync-report-<date>.json`，可在蒸馏结束后 `POST /api/v1/admin/sync/report/{id}/refresh` 覆盖刷新为最终统计 |

要点：只对新增与实质修改的题目入队蒸馏（仅格式变化不入队）；蒸馏结果必须十段齐全且自洽，否则置 `review_required` 进入审核队列；任何阶段异常都保留旧版本、不覆盖正式数据。详见 [docs/task05-final-report.md](docs/task05-final-report.md)。

### 定时同步、人工审核与影响分析

- **按仓库定时同步**：`PATCH /api/v1/admin/repos/{id}` 设置 `auto_sync_enabled` 与 `sync_interval_minutes`（默认 1440 分钟）；`GET /api/v1/admin/sync/schedule` 查看每个仓库是否到期、下次到期时间。自动触发由 API 进程内循环完成（`XINGCE_AUTO_SYNC_ENABLED=1`，`XINGCE_AUTO_SYNC_TICK_SECONDS=60`，默认关闭），也可手动 `POST /api/v1/admin/sync/run-due`；单个仓库失败不影响其它仓库，失败同样记录 `last_auto_sync_at` 避免热循环。到期仓库走**增量**路径（`sync_diff_service.apply_repository_sync`）：拉取远程、比较上次同步 commit 与 HEAD 的 qid 级差异，只导入变更（新增/改版/归档），仅为实质变化入队蒸馏，成功后推进 `last_sync_commit`，下一次不会重复处理同一区间；带 `source_dir` 的本地目录源仍走幂等全量导入。
- **数据源血缘**：注册 Fork 时用 `parent_repository_id` 指向父仓库、`upstream_full_name` 记录上游 owner/repo；自引用或父仓库不存在返回 400。
- **人工审核**：蒸馏结果十段不全、缺答案、缺图或解析疑似有误时任务置 `review_required`；`POST /api/v1/admin/distill/tasks/{id}/approve|reject`（前端「蒸馏任务」页「通过 / 驳回」）人工裁决——通过后任务转 `success` 并立即聚合知识卡（新版本进入待发布审核），驳回转 `failed` 且**不**聚合。
- **影响分析**：`GET /api/v1/admin/knowledge/impact?qids=...` 返回受影响考点/知识卡/关联 id、是否需要重建检索索引，以及可直接归档的 Markdown 报告（前端「知识卡审核」页「影响分析」）。

## 约束
- `questions.qid` 唯一；同步只允许按 qid 增量更新，不覆盖用户学习数据；正式数据保护：同步不覆盖官方题源内容。
- 同步依赖本机 `git`（无 git 时同步接口返回 502 `SyncError`）；`role=official` 的仓库拒绝直接同步到默认分支，`role=local` 的内部记录（`local/corpus`）只记录本地导入、不触发 git。
- 题目正文、选项、答案与解析的版本快照保存在版本表和 JSON 字段中，答题记录通过 `question_version_id` 与 qid 双锚定。
- 检索：`question_fts` / `knowledge_fts` 为 FTS5 `tokenize='trigram'` 虚拟表，启动时按需重建；查询长度 < 3 字符或 FTS 异常时自动回退 LIKE。
- Windows 下 SQLite 批量导入需要 `PRAGMA temp_store=MEMORY`（见 `app/database.py`），否则大事务在文件型临时存储上会报 `unable to open database file`。
- 无模型配置时蒸馏任务保持 `pending`，不生成伪结果；外部模型仅在显式配置 OpenAI 兼容 `base_url` + `api_key` 时调用。
- 蒸馏入队按「题目 + 题目版本」去重：同一未变化题目重复入队只会返回既有 pending 任务，不会重复消耗模型额度。
- 依赖版本以 `backend/requirements.txt` 固定（fastapi 0.115.6 / SQLAlchemy 2.0.36 / alembic 1.14.0 / pydantic 2.10.4 / httpx 0.28.1），验收与测试均在该版本组合下通过。

详细部署步骤见 [docs/deployment.md](docs/deployment.md)，接口契约见 [docs/api.md](docs/api.md)，前端规范见 [docs/ui-spec.md](docs/ui-spec.md)。
