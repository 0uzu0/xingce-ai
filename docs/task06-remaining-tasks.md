# 专项任务06 剩余任务清单

> 依据：`docs/task06-final-report.md`（2026-12-11）。按“必须先做 → 可排期”排序。

## A. 上线前必须补验（本机无 Docker / 无外网，无法验证）

| # | 任务 | 验收方式 | 负责人建议 |
| --- | --- | --- | --- |
| A1 | `docker compose config` 语法+变量终验 | 在有 Docker 的机器执行，输出完整解析结果 | 运维 |
| A2 | `docker build` 新多阶段 Dockerfile（非 root uid 10001、含 git/ca-certificates） | 镜像构建成功 + 容器内 `/health` 200 | 运维 |
| A3 | 四服务实跑：api / web / worker / scheduler | `docker compose up -d` 后 `docker compose ps` 全 healthy；worker 日志出现队列循环；scheduler 日志出现定时同步（`XINGCE_SYNC_ENABLED=true` 时） | 运维 |
| A4 | 持久卷验证：`xingce-data` named volume 写入/重建容器后数据仍在 | 重启容器后 questions 仍 3371 | 运维 |
| A5 | GitHub Actions 全流水线 + GHCR 推送 | push 到 main，观察 frontend/backend/docker/report 四 job 全绿 | 研发 |
| A6 | 生产 Nginx 反向代理 + 前端刷新 404 兜底 | 浏览器直连域名刷新 `/questions/1` 不 404 | 运维 |

## B. 缺陷修复（建议本次修）

| # | 任务 | 现状 | 修复规模 |
| --- | --- | --- | --- |
| B1 | **DEF-1（P1）**：`backend/app/services/sync_facade.py:29-40` `POST /admin/sync` 对已存在仓库永远 400 | 已复现（HTTP 400 `name or full_name/url is required`） | 1 行：`else` 分支直接复用 repo 继续同步；补 1 条回归测试 |
| B5 | **DEF-5（P2，运维）**：正式库 `alembic_version` 为空，对现有库跑 `alembic upgrade head` 会 `table users already exists` 失败 | 已实测；正式库 schema 与迁移 0005 要求完全一致（missing=none） | 部署手册写明：**现有库不做 alembic**，如需纳管执行 `alembic stamp head`；CI 新库路径不变 |
| B2 | DEF-2（P3）：`distill_worker.run_pending` 的 `success` 计数含聚合结果 | `processed=1` 而 `success=2` | 计数口径统一 |
| B3 | DEF-3（P3）：`backend/app/config.py:35,101` 死配置（`AUTO_SYNC_ENABLED` / `auto_import_on_startup` 无消费点） | 设置不生效 | 接上消费点或删除并更新 `.env.example` |
| B4 | DEF-4（P3）：仓库根遗留大文件（`xingce_corrupted_versions_*.db` 95.5 MiB、`xingce_backup_before_sync_*.db` 41 MiB、`xingce_backup_before_schema_*.db` 40 MiB、`.tmp-backup-test/`） | 仍在 `backend/data/` 与仓库根 | 移入 `backend/backups/` 或归档，`.gitignore` 兜底 |

## C. 功能与质量

| # | 任务 |
| --- | --- |
| C1 | AI 九段式讲解**内容质量**人工抽查（接真实模型后抽 10 题：是否引官方解析、有无编造答案、九段是否齐全） |
| C2 | 真实模型下的蒸馏成本/时延基线（当前 mock 只证明链路） |
| C3 | 知识卡/知识点/关联为空（0 条）——确认这是“尚未导入”而非“导入链路缺失”；如需上线即有内容，执行一次全量蒸馏+知识聚合 |
| C4 | Playwright E2E：**配置与 11 条用例已交付**（`frontend/playwright.config.ts`、`frontend/e2e/core-flow.spec.ts`、`mobile-offline.spec.ts`、`mock-backend.ts`），本机无外网未执行；目标机跑 `npx playwright install --with-deps chromium && npm run test:e2e` |
| C7 | 本机 `vite build` 需把 `$env:TMP/$env:TEMP` 指向项目内可写目录（`%TEMP%` ACL 导致的 `esbuild ... Access is denied`）；Linux CI 无此问题，若长期在本机出包可写进 npm script |
| C5 | 备份自动化：`scripts/backup_db.ps1` 的 schtasks 示例需在目标机实际注册并跑一次夜间任务 |
| C6 | 恢复演练后必须补一次“登录 + 练习”烟测（`restore_db.py` 已提示，但未纳入自动化） |

## D. 建议的下一步顺序

1. B1（1 行修复 + 回归测试）→ 重新跑 `pytest` + `.e2e/acceptance.py`（把项 8 改回 `/admin/sync` 验证修复）
2. A1–A4 在目标 NAS/服务器上执行；同机执行 C5
3. A5 push 后观察 CI
4. C1/C2 接真实模型后做
5. B2–B4 与 DEF-4 清理排入下个迭代
