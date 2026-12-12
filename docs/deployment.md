# 部署说明

## 两种部署方式

| 方式 | 命令 | 适用 |
| --- | --- | --- |
| 拉镜像（推荐） | `docker compose pull && docker compose up -d` | 绿联 NAS、服务器 |
| 本地构建 | `docker compose -f docker-compose.yml -f docker-compose.build.yml up -d --build` | 开发机、无 GHCR 访问 |

绿联 NAS 的逐步说明见 [deploy-ugreen.md](deploy-ugreen.md)。

## 镜像与发布

打 tag 触发 `.github/workflows/release.yml`：先跑完整 CI（后端 19 项测试 + 前端构建），
再产出三个发布物并推到 GHCR：

| 产物 | 内容 |
| --- | --- |
| `ghcr.io/0uzu0/xingce-ai-api:<tag>` | 后端镜像（含 git，供题库同步使用） |
| `ghcr.io/0uzu0/xingce-ai-web:<tag>` | 前端镜像（nginx + 已构建 SPA） |
| `xingce-ai-src-*.zip` / `xingce-ai-deploy-*.zip` / `xingce-ai-*.bundle` | 源码包 / 源码+dist 包 / git 历史 |

发布：`git tag v0.1.0 && git push origin v0.1.0`。

## 目录与数据
- Compose 文件：`deploy/docker-compose.yml`，环境变量示例：`deploy/.env.example`。
- 容器内数据目录 `/app/data`（SQLite `xingce.db`、`staging/` 同步暂存），通过 `./data:/app/data` 持久化。
- 语料目录挂载到 `/app/corpus:ro`，只作为真实语料输入，不进入镜像。

## Docker Compose
```bash
cd deploy
cp .env.example .env          # 至少改 XINGCE_SECRET_KEY、XINGCE_ADMIN_*
docker compose pull
docker compose up -d
```

服务：
- Web: `http://<host>:8080`（nginx 托管 SPA，`/api` 反代到 `api:8000`；`web` 依赖 `api` 健康后启动）
- API: 仅容器网络暴露 8000，默认不映射到宿主；healthcheck 轮询 `/api/v1/health`

迁移：应用启动时 `create_all` 会补齐表结构；需要严格迁移时
```bash
docker compose exec api alembic upgrade head
```

### 数据卷权限与只读降级

镜像以 `xingce`（uid 10001）运行，入口脚本 `docker-entrypoint.sh` 会先以 root
修正 `$XINGCE_DATA_DIR`（默认 `/app/data`）属主再降权，因此旧镜像留下的
root 属主卷、或 NAS 上手工建的目录都能直接升级。若目录本身不可写（`:ro`
挂载、只读共享），入口脚本 chown 失败，后端不再 crash-loop，而是：

- 记录一条含路径与 uid 的 `xingce.db` 错误日志；
- 跳过 DDL/FTS/管理员引导，只读启动，写接口返回 5xx；
- `/api/v1/health` 返回 `{"status": "degraded", "database": "read-only"}`。

修好属主后 `docker compose up -d --force-recreate api` 即可恢复正常。
SQLite 不要放在 SMB/NFS 上（WAL 与文件锁不可靠）。

## 配置
- `XINGCE_VERSION`：镜像 tag，与 Release 一致；空则 `latest`。
- `XINGCE_PORT`：宿主端口，默认 8080。
- `XINGCE_DATABASE_URL` / `DATABASE_URL`：完整 SQLAlchemy URL；默认由 `XINGCE_DB_PATH` 推导（`XINGCE_*` 优先）。
- `XINGCE_SOURCE_PATH`：真实题库目录（容器内 `/app/corpus`）；`XINGCE_SOURCE_REPO` 可填仓库 URL。
- `XINGCE_SECRET_KEY`：JWT 签名密钥；生产环境必须替换。
- `XINGCE_ADMIN_EMAIL` / `XINGCE_ADMIN_PASSWORD`：首次启动自动创建管理员；已存在时只修复角色，不重置密码。
- `XINGCE_ALLOW_ADMIN_SELF_REGISTER`：默认 `false`，`POST /auth/register` 传 `role=admin` 会返回 400。
- `XINGCE_CORS_ORIGINS`：逗号分隔的来源列表。
- `XINGCE_GITHUB_STAGING_PATH`：GitHub 同步暂存目录，默认 `data/staging`；按 `<owner__repo>` 克隆，需要 `git`（镜像已内置，缺失时同步接口返回 502）。
- `OPENAI_API_KEY` / `OPENAI_BASE_URL` / `OPENAI_MODEL`：可选（也接受 `XINGCE_AI_*` 前缀）；也可以在管理后台「系统设置 → AI 接入」直接填写（密钥 Fernet 加密存入 `ai_settings` 表、只回显掩码）。**环境变量优先于网页配置**：两者都填时以环境变量为准，`XINGCE_AI_KEY_SOURCE` 语义为 `env`/`database`/`none`。留空时蒸馏任务保持 `pending`，AI 讲解回退本地知识卡，不调用伪实现。

## 验收与自检
```powershell
backend\.venv\Scripts\python.exe scripts\verify_e2e.py   # 端到端
cd backend; .venv\Scripts\python.exe -m pytest -q        # 19 项测试
.venv\Scripts\python.exe -m alembic upgrade head         # 迁移与模型逐列一致
```

## 备份
停止 API 后复制 `data/` 下 `xingce.db` 与 `xingce.db-wal`/`-shm`；恢复时保持同目录同文件名。题库正文、图片与用户答题记录不得提交到公开仓库。
