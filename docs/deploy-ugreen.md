# 绿联 NAS（UGOS Pro）Docker Compose 部署

镜像由 GitHub Actions 在打 tag 时自动构建并推送到 GHCR，NAS 上只拉取、不编译。
发布页：<https://github.com/0uzu0/xingce-ai/releases>

| 镜像 | 说明 |
| --- | --- |
| `ghcr.io/0uzu0/xingce-ai-api` | FastAPI 后端 + SQLite |
| `ghcr.io/0uzu0/xingce-ai-web` | Nginx 托管的 Vue 前端，`/api` 反代到 api |

## 1. 准备目录

SSH 登录 NAS（或使用 UGOS 的「文件管理」）建目录：

```bash
mkdir -p /volume1/docker/xingce-ai/data /volume1/docker/xingce-ai/corpus
cd /volume1/docker/xingce-ai
```

把仓库里的两个文件放到该目录：

```bash
# 方式 A：从 Release 的 deploy 包解压后拷贝
#   解压 xingce-ai-deploy-*.zip，把 deploy/docker-compose.yml、deploy/.env.example 拷到当前目录
# 方式 B：直接下载
curl -fLO https://raw.githubusercontent.com/0uzu0/xingce-ai/main/deploy/docker-compose.yml
curl -fLO https://raw.githubusercontent.com/0uzu0/xingce-ai/main/deploy/.env.example
mv .env.example .env
```

## 2. 写 `.env`

```ini
XINGCE_VERSION=v0.3.0          # 与 Release tag 一致
XINGCE_PORT=8080               # 网页端口，冲突就换
TZ=Asia/Shanghai

XINGCE_SECRET_KEY=<openssl rand -hex 32 的输出>
XINGCE_CORS_ORIGINS=*

# 首次启动会自动创建这个管理员账号（已存在则只修复角色，不会重置密码）
XINGCE_ADMIN_EMAIL=admin@example.com
XINGCE_ADMIN_PASSWORD=换成你的强密码

# 模型接入：可直接留空，登录后台「系统设置 → AI 接入」在线填写（加密入库，只回显掩码）
# 两者都填时环境变量优先
OPENAI_API_KEY=
OPENAI_BASE_URL=
OPENAI_MODEL=
```

`openssl rand -hex 32` 在 NAS 上不可用时，用任意 64 位十六进制串代替即可。

## 3. 启动

```bash
cd /volume1/docker/xingce-ai
docker compose pull
docker compose up -d
docker compose ps          # api 应为 healthy
```

访问 `http://<NAS-IP>:8080`，用上面的 `XINGCE_ADMIN_EMAIL` / `XINGCE_ADMIN_PASSWORD` 登录。

> 镜像已设为公开（匿名 `docker pull` 可用，已验证 v0.1.0）。若你把包改回私有，
> `docker compose pull` 会报 `unauthorized`：`echo <有 read:packages 权限的 PAT> | docker login ghcr.io -u 0uzu0 --password-stdin`，
> 或改用源码构建（见第 8 节）。

UGOS 图形界面同样可用：**Docker → 项目 → 新增 → 选择该目录的 docker-compose.yml**，
端口映射保持 `8080:8080`（v0.2.2 起容器内 nginx 监听 8080；更早的镜像为 `8080:80`）。

## 4. 导入题库（二选一）

**A. 上传语料到 NAS（离线）**

把题库 Markdown 目录放到 `/volume1/docker/xingce-ai/corpus/`，然后：

```bash
docker compose exec api python -m app.cli import /app/corpus
docker compose exec api python -m app.cli check     # 一致性检查
```

**B. 从 GitHub 同步（在线，增量）**

后台已内置 git 同步，登录后调用管理接口即可：

```bash
TOKEN=<登录返回的 access_token>
curl -X POST http://<NAS-IP>:8080/api/v1/admin/repos \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"full_name":"0uzu0/xingcezhenti","url":"https://github.com/0uzu0/xingcezhenti","branch":"main","role":"official"}'

curl -X POST http://<NAS-IP>:8080/api/v1/admin/repos/1/sync \
  -H "Authorization: Bearer $TOKEN"
```

同步会 `git clone --depth 1` 到 `/app/data/staging`，按 qid 增量导入并记录 commit sha，
重复同步不会重复插入，也不会动答题记录。

## 5. 蒸馏知识卡

配置了模型后：

```bash
curl -X POST http://<NAS-IP>:8080/api/v1/admin/distill/enqueue \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"limit":50}'
curl -X POST http://<NAS-IP>:8080/api/v1/admin/distill/process \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"limit":20}'
```

`GET /api/v1/admin/distill` 查看 pending/succeeded/failed 计数。

## 6. 升级

```bash
cd /volume1/docker/xingce-ai
sed -i 's/^XINGCE_VERSION=.*/XINGCE_VERSION=v0.2.4/' .env
docker compose pull
docker compose up -d
```

数据都在 `./data`（SQLite + staging），升级镜像不会丢。启动时后端会自动
`create_all` 补齐新表，也可手动 `docker compose exec api alembic upgrade head`。

## 7. 备份

```bash
cd /volume1/docker/xingce-ai
tar czf /volume1/backup/xingce-$(date +%F).tar.gz data .env
```

> 上面这条适用于把 `data` 目录 bind mount 进容器的写法。若用默认的 named volume
> `xingce-data`（数据不在 `./data` 里），改成从卷里打包：

```bash
docker run --rm -v xingce-ai_xingce-data:/data -v /volume1/backup:/backup alpine \
  tar czf /backup/xingce-$(date +%F).tar.gz -C /data .
cp .env /volume1/backup/.env.$(date +%F)
```

> 卷名以 `docker volume ls | grep xingce` 为准（项目名不同则前缀不同）。恢复：
> `docker run --rm -v <卷名>:/data -v /volume1/backup:/backup alpine tar xzf /backup/xingce-<日期>.tar.gz -C /data`

SQLite 使用 WAL 模式，热备份建议先停 api：

```bash
docker compose stop api && tar czf /volume1/backup/xingce-$(date +%F).tar.gz data && docker compose start api
```

## 8. 无 GHCR 访问时本地构建

```bash
docker compose -f docker-compose.yml -f docker-compose.build.yml up -d --build
```

前端构建在 NAS 上约需 2GB 内存，较慢；能拉镜像就别构建。

## 9. 排错

| 现象 | 处理 |
| --- | --- |
| `api` 一直 unhealthy | `docker compose logs api`，多为 `/app/data` 无写权限 |
| `attempt to write a readonly database` / `exited with code 3 (restarting)` | 数据卷属主不是 uid 10001（旧镜像以 root 跑过，或 NAS 上手工建了目录）。镜像入口脚本会自动 `chown`，仍失败时手动：`docker compose run --rm --entrypoint sh api -c 'chown -R 10001:10001 /app/data'`，然后 `docker compose up -d` |
| `dependency failed to start: container xingce-ai-api is unhealthy` | 只是连坐：先修 api。api 修好后 web 会自动重启；必要时 `docker compose up -d --force-recreate web` |
| `mkdir() "/var/cache/nginx/client_temp" failed (13: Permission denied)`、`nginx: [warn] the "user" directive makes sense only if the master process runs with super-user privileges` | 容器被强制以非 root 用户启动（compose 的 `user:`、UGOS 的 user 设置、K8s `runAsUser`）。v0.2.2 起 web 镜像改用非特权 nginx（监听 8080，pid/temp 在 `/tmp`），任意 uid 都能起；旧镜像请去掉 `user:` 覆盖或设 `user: "0:0"` |
| 日志出现 `running as uid 10000:10000 but /app/data is not writable by it` | 平台强制了 uid，而数据卷属主不是它。见 §9.2 |
| `python: can't open file '/opt/worker.py': [Errno 13] Permission denied`（v0.2.2 及更早） | 旧镜像把 `deploy/worker.py`、`deploy/scheduler.py` 从宿主目录 bind mount 进容器；若这两个文件是 root:root 0600（用 root 解压 zip、umask 077 创建），非 root 容器读不到。临时修：`chmod -R a+rX deploy`；v0.2.3 起入口脚本已烧进镜像，不再挂载 |
| `/api/v1/health` 返回 `"status": "degraded"`、`"database": "read-only"` | 后端以只读模式活着（防止 crash-loop），按上一行修权限；修好后重启 api |
| 8080 打不开 | `docker compose ps` 看 web 是否起来；确认端口没被 UGOS 应用占用 |
| 登录 401 | 用 `.env` 里的 `XINGCE_ADMIN_EMAIL`；改过密码后 env 里的旧密码不再生效 |
| 注册返回 400 "Admin registration is disabled" | 正常：管理员只能由 env 引导创建，前端注册默认是 student |
| 同步 502 SyncError | 容器内没有 git 或网络不通：`docker compose exec api git --version` |
| 同步返回 `blocked: true`、日志 `github_sync_blocked` | 设计如此：`role=official` 的仓库不允许同步 `main`/`master`/`trunk`。自己的 fork 在仓库列表「设置」里把角色改成 **派生 fork**（v0.3.1 起可选），或 `PATCH /api/v1/admin/repos/1 {"role":"fork"}` |
| 想删掉一个仓库 | 仓库列表「删除」默认**归档**：从列表隐藏、关闭定时同步，同步历史与来源文件保留，勾选「显示已归档」可恢复；「设置 → 彻底删除」仅在该仓库没有同步历史/来源文件时可用（否则 409 提示改用归档） |

### 9.1 数据卷权限（v0.2.x 升级必读）

镜像以非 root 用户 `xingce`（uid 10001）运行。v0.2.0 起镜像入口脚本（v0.2.1 修掉 DDL 失败仍退出）
`/app/docker-entrypoint.sh` 会先以 root 修正 `$XINGCE_DATA_DIR`（默认
`/app/data`）的属主再降权，因此：

- named volume `xingce-data` 无需手工 chown；
- 绑定挂载 NAS 共享目录（如 `/volume1/docker/xingce-ai/data:/app/data`）时，
  入口脚本同样会尝试 chown；若该目录本身只读（SMB/NFS 只读、`:ro`），chown
  失败，后端会以只读模式启动并在 `/health` 报 `degraded`；
- 不要把 SQLite 放在 SMB/NFS 上：WAL 与文件锁在部分网络文件系统上不可靠，
  请用本地磁盘目录或 named volume。

后端启动时若发现数据库不可写，不会再退出，而是记录一条含路径与 uid 的错误
日志并继续提供只读服务，`/api/v1/health` 返回 `"status": "degraded"`、
`"database": "read-only"`，方便进入容器排查而不是无限重启。

### 9.2 平台强制了别的 uid（v0.2.2）

有些环境不让容器以 root 启动：compose 里写了 `user: "10000:10000"`、UGOS
的 Docker 界面指定了运行用户、K8s 设了 `runAsUser`。此时入口脚本没有权限
chown，日志会明确写出冲突：

```
xingce-entrypoint: warning: running as uid 10000:10000 but /app/data is not writable by it.
xingce-entrypoint: fix on the host: sudo chown -R 10000:10000 <host path mounted at /app/data>
```

两种修法，任选其一：

1. **让属主跟随平台 uid**（推荐，权限最小）：

   ```bash
   # 宿主机上，对 compose 里挂到 /app/data 的那个目录执行
   sudo chown -R 10000:10000 /volume1/docker/xingce-ai/data
   # 并在 deploy/.env 里对齐，入口脚本的写探针与降权都按这个 uid
   XINGCE_RUN_UID=10000
   XINGCE_RUN_GID=10000
   docker compose up -d --force-recreate api worker scheduler
   ```

2. **去掉非 root 限制**，让入口脚本自己 chown 到 10001：
   删除 compose / 平台设置里的 `user:`（或设为 `user: "0:0"`）。

web 容器不需要这一步：v0.2.2 起它基于 `nginx-unprivileged`，以 8080 监听、
pid 与临时文件都在 `/tmp`，任何 uid 都能启动。旧版本镜像在非 root 下会以
`mkdir() "/var/cache/nginx/client_temp" failed` 反复重启。
