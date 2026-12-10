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
- `backend/app`：应用包（配置、数据库、模型、API、服务）。
- `backend/migrations`：Alembic 环境及初始迁移 `0001_initial.py`（26 张业务表，与 `app.models` 逐列一致）。
- `backend/tests`：pytest 用例（认证、导入幂等、检索、答题/考试/错题/收藏/知识卡、历史保留）。
- `frontend`：Vue 3 + Vite 前端；`frontend/nginx.conf` 负责 SPA 路由与 `/api` 反向代理。
- `deploy`：Docker Compose（GHCR 镜像）、本地构建 override 与环境示例（api healthcheck + web 依赖健康后启动）。
- `docs`：`deployment.md`（部署）、`deploy-ugreen.md`（绿联 NAS）、`api.md`（接口契约）、`ui-spec.md`（前端设计规范）。
- `scripts/verify_e2e.py`：端到端验收脚本（真实题库导入 + 全接口冒烟）。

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

# 单元/集成测试（19 项，无题库语料时也可跑）
cd backend; .venv\Scripts\python.exe -m pytest -q
```

最近一次实测（真实题库 `xingcezhenti`，上游 `main` = `3016728e6f8e07e335904b849435f2f116893e48`）：
- 导入：437 套试卷、3370 道题、8418 条题目出现记录、3564 个版本快照、294 个材料块、5604 张图片；二次导入 `0 added / 0 modified`。
- 一致性：`unique_qid=3370`、`empty_answer=0`、`orphan_paper_questions=0`。
- 检索：`下列说法` 走 FTS5 trigram（5 命中），`逻辑` 走 LIKE 回退（5 命中）。
- 同步：`POST /api/v1/admin/repos` 注册仓库后 `POST /api/v1/admin/repos/{id}/sync` 会用 `git clone --depth 1` 落到 `XINGCE_GITHUB_STAGING_PATH/<owner__repo>`，再次同步走 `git fetch` + `reset --hard FETCH_HEAD`，并把 commit sha 记入 `github_repositories.last_sync_commit`；本次实测首次同步导入 3370 题，第二次同步 commit 未变、`added=0 / modified=0`。
- 流程：注册登录、练习自动保存/交卷、考试报告、错题本（答错自动入册）、收藏、统计、本地 AI 讲解、管理员统计与索引重建、复导入后学习历史保留，全部通过。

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
