# 任务六：部署 + CI 审计与补全报告

日期：2026-12-11 · 执行环境：Windows 11，PowerShell，**本机无 Docker**（`docker --version` 不存在），pip 外网被堵（`pyyaml` 安装多次挂起后中止）。

审计范围：`deploy/`、`backend/Dockerfile`、`.github/workflows/*.yml`、备份链（`scripts/`）。约束遵守情况：未改动 `backend/app` 代码、未改动 `frontend/src`、未写入任何 `.db`（备份测试全部在临时目录进行）。

---

## 一、问题清单

| # | 文件路径 | 严重度 | 描述 | 影响 | 修复 | 修复结果 |
|---|---|---|---|---|---|---|
| D1 | `deploy/docker-compose.yml` | 高 | 原版只有 `api`/`web` 两个服务，蒸馏队列（`distill_worker.run_pending`）只能靠有人打开管理页触发 API 才被处理，语料同步无定时执行载体 | 知识卡蒸馏不处理、语料不更新 | 新增 `worker`、`scheduler` 两个真实服务（复用 api 镜像 + 挂载 `deploy/worker.py`、`deploy/scheduler.py` 入口脚本，零改动 `backend/app`） | 4 服务齐备，脚本已就位；启动验证未做（无 Docker） |
| D2 | `deploy/docker-compose.yml` | 中 | 任务要求的 postgres/redis 六服务与实际代码不符：requirements.txt 无驱动、FTS5 硬依赖 SQLite（`backend/app/services/search_service.py:45-52`）、限流/JWT 吊销刻意无 Redis（`backend/app/middleware.py:5-7`、`backend/app/services/auth_service.py:27`） | 假配置：起两个无人连接的容器浪费资源且误导运维 | 决策：**不引入**，compose 头部写明完整决策链与迁移触发条件；真实服务为 api/web/worker/scheduler | 见 §二决策理由 |
| D3 | `deploy/docker-compose.yml` | 中 | 原版数据用 bind mount `./data`，迁移主机时路径耦合；备份目录无落位 | 可移植性差 | 改为 named volume `xingce-data:/app/data`（NAS bind mount 的替代写法保留在注释中） | 已改；启动验证未做 |
| D4 | `backend/Dockerfile` | 高 | 原版单阶段构建 + root 运行 | 镜像臃肿、容器逃逸风险高 | 重写为多阶段（builder venv → runtime 仅带 venv+代码），`useradd xingce (uid 10001)`、`chown /app/data`、`USER xingce`；`backend/.dockerignore` 确保 tests/data/.venv 不进构建上下文 | 已改；`docker build` 未验证（无 Docker） |
| D5 | `backend/Dockerfile` | 中 | 原版未装 `git`/`ca-certificates`，语料 GitHub 同步（clone/fetch staging）在容器内会失败 | scheduler 同步不可用 | runtime 阶段安装 `git ca-certificates` | 已改；运行验证未做 |
| D6 | `deploy/worker.py`（新增）、`deploy/scheduler.py`（新增） | 高 | distill worker 是库模块（`backend/app/services/distill_worker.py`），原仓库无任何独立进程入口 | 队列无人消费 | `worker.py`：循环调用 `recover_interrupted + run_pending(allow_local=True)`，心跳文件供 healthcheck；`scheduler.py`：`XINGCE_SYNC_ENABLED` 门控（默认关）周期跑 `scripts/sync_corpus.py` | 代码就位；未启动验证 |
| D7 | `deploy/.env.example` | 低 | 缺 worker/scheduler 新增变量的样例 | 运维不知道可调 | 追加 `XINGCE_WORKER_INTERVAL_SECONDS/BATCH_LIMIT/SYNC_ENABLED/SYNC_INTERVAL_SECONDS` | 已加 |
| D8 | `.github/workflows/ci.yml` | 高 | 原版前端 job 只跑 `npm run build`，缺独立 typecheck/test job；缺 Docker 镜像构建；缺 main 分支推送；缺更新报告 | 质量门禁缺失、镜像不发布到 GHCR（main 线） | 重写为 4 job：frontend（npm ci→typecheck→test→build）、backend（装依赖→compileall→alembic upgrade head→pytest）、docker（buildx 双镜像，login+push 仅 `push && refs/heads/main`，secrets 用 `GITHUB_TOKEN`）、report（GITHUB_STEP_SUMMARY 表格 + artifact） | 已改；Actions 实跑未验证（需 push） |
| D9 | `.github/workflows/ci.yml` | 中 | 镜像推送条件与 secrets 用法无硬编码密钥（审计通过），但原版完全没有 push 步骤 | 部署文档 `docker compose pull` 拉不到 main 最新镜像 | docker job 内实现 push（仅 main），凭据全部走 `${{ secrets.GITHUB_TOKEN }}` | 已改 |
| D10 | `.github/workflows/release.yml` | 低 | 审计通过：tag 触发 → ci(workflow_call) → package → image（GHCR push，`GITHUB_TOKEN`）→ release；无硬编码密钥；与 ci.yml 的 push 条件不冲突（tag 上 ci 的 docker push 不触发） | — | 无需修改 | 保留原样 |
| D11 | `backend/app/config.py:35,101` | 低 | `XINGCE_AUTO_SYNC_ENABLED` 与 `auto_import_on_startup` 定义后全后端无消费点（grep 无引用） | 死配置误导运维 | 未改（约束禁止动 backend/app）；已在 compose 侧不引用该变量，改用 scheduler 容器实现同步 | 记录在案，建议后续清理 |
| D12 | `frontend`（本机） | 低 | 本机 `npm run build` 首次失败：TS2688「Cannot find type definition file for 'node'」，随后 esbuild 临时文件 Access denied；设置 `TMP=frontend\.build-temp` 后构建成功（vite 10.49s） | 仅本机环境噪声；CI ubuntu 干净环境不受影响 | 未改仓库配置；本地验证改用 `TMPDIR` 规避 | 构建最终通过 |
| D13 | 备份链（改动前） | 高 | 无任何备份脚本/保留策略/恢复工具 | 用户学习数据（user_answers/wrong_questions/favorites）无灾难恢复手段 | 新增 `scripts/backup_db.py`（SQLite backup API + integrity_check + 14 天保留 + `--include-config`）、`scripts/backup_db.ps1`（Windows 入口+日志+schtasks 示例）、`scripts/restore_db.py`（确认提示→行数预览→旧库改名保留→恢复后 integrity_check） | 实测通过（§四） |
| D14 | `scripts/sync_corpus.py:224` | 通过 | 同步前备份已内置（`xingce_backup_before_sync_*.db`）；新保留策略按文件名前缀区分，互不清理 | — | 一致性确认 | 无需改 |

---

## 二、compose 服务清单与 postgres/redis 决策

最终 `deploy/docker-compose.yml` 四个真实服务：

| 服务 | 镜像 | 职责 | 健康检查 | 依赖 |
|---|---|---|---|---|
| `api` | ghcr.io/0uzu0/xingce-ai-api | FastAPI 主服务 | HTTP `/api/v1/health` | — |
| `web` | ghcr.io/0uzu0/xingce-ai-web | nginx 前端 + 反向代理（`/api` → api:8000，见 `frontend/nginx.conf`） | wget / | api `service_healthy` |
| `worker` | 同 api | distill 队列消费循环 | 心跳文件 mtime | api `service_healthy` |
| `scheduler` | 同 api | 定时语料同步（默认关） | 心跳文件 mtime（1h） | api `service_healthy` |

全部服务：`restart: unless-stopped`、`json-file` 日志 10m×3 轮转（`x-logging` 锚点）、named volume `xingce-data` 持久化、密钥全部经 `deploy/.env`（`env_file`）注入，compose 内无任何明文密钥。

**postgres/redis 决策：不引入**（理由，已写入 compose 头注释）：
1. 代码零集成——`backend/requirements.txt` 无 psycopg/redis 驱动，grep 全 backend 无 redis 调用；限流中间件与 JWT 吊销集合是刻意的进程内实现（带源码注释）。
2. 全文检索硬依赖 SQLite FTS5（`CREATE VIRTUAL TABLE ... USING fts5`），Alembic 迁移按 SQLite 方言编写；切 Postgres 必须改 `backend/app` + 迁移，违反「不动 backend/app」约束。
3. 任务同时禁止「造假配置」——保留两个无代码路径连接的服务正是造假。故真实栈为 SQLite（WAL + busy_timeout=10000，多容器单写多读安全），迁移 Postgres 的触发条件与证据链已写进注释。

**反向代理取舍**：沿用 `frontend/nginx.conf`（web 容器内置），不引入独立 Caddy/nginx 服务——单前端+单 API 的拓扑下独立网关层是多余一跳；TLS 由 NAS/宿主层终止。

---

## 三、CI 步骤覆盖情况（重写后的 ci.yml）

| 要求 | 状态 | 位置 |
|---|---|---|
| 前端依赖安装 | ✅ `npm ci` | frontend job |
| 前端类型检查 | ✅ `npm run typecheck`（vue-tsc --noEmit） | frontend job |
| 前端测试 | ✅ `npm run test`（vitest run，jsdom） | frontend job |
| 前端生产构建 | ✅ `npm run build`，artifact 上传 | frontend job |
| 后端依赖安装 | ✅ `python -m pip install -r backend/requirements.txt` | backend job |
| 后端测试 | ✅ `python -m pytest`（本机同套件 95 passed / 1 skipped） | backend job |
| 数据库迁移检查 | ✅ `alembic upgrade head`（SQLite 临时库） | backend job |
| Docker 镜像构建 | ✅ buildx，api/web 矩阵，gha cache | docker job（needs 前后端） |
| 镜像推送（仅 main/release） | ✅ push 仅 `refs/heads/main`；release 走 release.yml 的 image job；凭据 `${{ secrets.GITHUB_TOKEN }}`，无硬编码密钥（ci/release 两文件均审计确认） | docker job / release.yml |
| 更新报告 | ✅ report job（`if: always()`）写 GITHUB_STEP_SUMMARY + `ci-report.md` artifact | report job |

**未验证**：GitHub Actions 实际运行需 push 后观察；本机无法执行 `act`。

---

## 四、备份测试证据

完整输出：`docs/task06-backup-test-evidence.txt`（backup → restore → integrity_check 闭环 + 保留策略实测，2026-12-11）。要点：
- 备份 40.54 MiB 副本，`integrity_check: ok`，exit 0；
- `restore_db.py --yes` 恢复成功，恢复前后 integrity 均 ok，exit 0；
- 独立复核 `integrity_check: ok`，`questions=3370` / `question_versions=3564` 与源一致；
- 20 天旧备份在 `--keep-days 14` 下被正确删除；
- 全程在临时目录（已清理），**正式库 `backend/data/xingce.db` 全程未触碰**。
手册：`docs/task06-backup-manual.md`（含 Windows 任务计划 + Linux cron 双版）。

---

## 五、未完成 / 未验证项（明确清单）

| 项 | 原因 |
|---|---|
| `docker compose up` 启动验证 | 本机无 Docker（`docker --version` 不存在） |
| `docker compose config` 权威语法校验 | 同上；且本机 pip 外网被堵装不了 pyyaml，无法跑 yaml.safe_load。替代验证：全文件无 Tab、锚点 `&backend-env`/`*backend-env`/`*default-logging` 引用逐条核对、结构人工复核 —— **语法校验为人工级，非工具级** |
| `docker build`（backend/Dockerfile 重写版） | 无 Docker |
| worker/scheduler 心跳 healthcheck 行为 | 无 Docker，无法起容器 |
| GitHub Actions 全流水线 | 需 push 到 GitHub 后观察 |
| 镜像推送到 GHCR | 同上 |
| `backend/app/config.py` 死配置清理（D11） | 任务约束禁止改 backend/app |

其余全部修复项（compose 四服务、Dockerfile 多阶段非 root、CI 四 job、备份/恢复脚本）均已完成并通过本机可执行层面的验证（前端 typecheck/test/build、后端 pytest 95 passed、迁移 alembic upgrade head、备份闭环实测）。
