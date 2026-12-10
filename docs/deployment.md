# 部署说明

## 目录与数据
- Compose 文件：`deploy/docker-compose.yml`，环境变量示例：`deploy/.env.example`。
- SQLite 数据库默认位于仓库根 `data/xingce.db`，容器内为 `/app/data/xingce.db`，通过 `../data:/app/data` 卷持久化。
- 题库源文件挂载在 `../data/source:/source:ro`，只作为真实语料输入，不进入镜像。

## Docker Compose
```bash
cp deploy/.env.example deploy/.env
# 编辑 deploy/.env，至少修改 XINGCE_SECRET_KEY
cd deploy
docker compose up -d --build
```

服务：
- API: `http://localhost:8000`（容器内 healthcheck 轮询 `/api/v1/health`）
- Web: `http://localhost:8080`（nginx 托管 SPA，并把 `/api` 反向代理到 `api:8000`；`web` 依赖 `api` 健康后启动）

迁移在应用启动前手动执行：
```bash
cd backend
alembic upgrade head
```

如需要在容器内执行：
```bash
docker compose -f deploy/docker-compose.yml exec api alembic upgrade head
```

## 配置
- `XINGCE_DATABASE_URL` / `DATABASE_URL`：完整 SQLAlchemy URL；默认由 `XINGCE_DB_PATH` 推导（`XINGCE_*` 优先）。
- `XINGCE_DB_PATH`：SQLite 文件路径，默认 `data/xingce.db`。
- `XINGCE_SOURCE_PATH` / `SOURCE_PATH`：真实题库目录；`XINGCE_SOURCE_REPO` 可填仓库 URL。
- `XINGCE_SECRET_KEY`：JWT 签名密钥；生产环境必须替换。
- `XINGCE_CORS_ORIGINS`：逗号分隔的来源列表。
- `XINGCE_GITHUB_STAGING_PATH`：GitHub 同步暂存目录，默认 `data/staging`；同步时按 `<owner__repo>` 在其下克隆，需要本机 `git`（缺失时同步接口返回 502）。
- `OPENAI_API_KEY` / `OPENAI_BASE_URL` / `OPENAI_MODEL` / `OPENAI_TIMEOUT`：可选（也接受 `XINGCE_AI_*` 前缀）；留空时蒸馏任务保持 `pending`，AI 讲解回退本地知识卡，不调用伪实现。

## 验收与自检
```powershell
backend\.venv\Scripts\python.exe scripts\verify_e2e.py   # 端到端
cd backend; .venv\Scripts\python.exe -m pytest -q        # 17 项测试
.venv\Scripts\python.exe -m alembic upgrade head         # 迁移与模型逐列一致
```

## 备份
停止 API 后复制 `data/xingce.db` 与 `data/xingce.db-wal`/`-shm`；恢复时保持同目录同文件名。题库正文、图片与用户答题记录不得提交到公开仓库。
