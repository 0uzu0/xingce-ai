# 备份与恢复手册（任务三）

适用对象：行测 AI 学习平台（xingce-ai）。所有备份/恢复脚本位于 `scripts/`。

## 1. 备份什么、在哪

| 数据 | 位置 | 覆盖方式 |
|---|---|---|
| **全部用户学习数据** | `backend/data/xingce.db`（单库） | `backup_db.py` 每日全量 |
| ├ 用户答题记录 | 同库 `user_answers` 表 | 同上 |
| ├ 错题本 | 同库 `wrong_questions` 表 | 同上 |
| ├ 收藏 | 同库 `favorites` 表 | 同上 |
| ├ 用户账号 | 同库 `users` 表 | 同上 |
| └ 题库/知识卡 | 同库 `questions` / `knowledge_cards` 等 | 同上 |
| 配置密钥 | `backend/.env`、`deploy/.env` | `backup_db.py --include-config` |
| 语料仓库 | `data/source/xingcezhenti`（独立 git checkout，可重克隆） | `--include-config` 写入 `corpus.txt` 指针（origin + HEAD），恢复 = 重新 clone 后 `git checkout <head>` |

关键事实：**用户学习数据与题库在同一个 SQLite 文件里**，所以备份这一个文件
即覆盖全部学习数据，不需要分库备份。库处于 WAL 模式，裸拷贝可能拿到不一致
快照——脚本因此优先走 SQLite backup API（在线一致性快照），失败才回退
copy2 + `-wal/-shm` 边车文件。

备份输出（默认）：`backend/backups/xingce_backup_YYYYMMDD_HHMMSS.db`，
配置在 `backend/backups/config_<stamp>/`。

## 2. 每日备份

### 脚本

```powershell
# Windows（推荐入口，自动加 --include-config 并写日志）
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\backup_db.ps1

# 或直接用 Python（跨平台）
backend\.venv\Scripts\python.exe scripts\backup_db.py --keep-days 14 --include-config
```

行为（`scripts/backup_db.py`）：
1. SQLite backup API 生成一致性快照（在线执行，不必停服务）；
2. 备份后 `PRAGMA integrity_check`，结果非 `ok` 直接删除该副本并以退出码 2 失败；
3. 保留策略：默认删除 `--out-dir` 中 14 天前的 `xingce_backup_*.db`（`--keep-days` 可调）；
4. `--include-config`：附带 `backend/.env`、`deploy/.env`、`corpus.txt`（语料 repo 指针）。

注意：保留策略**只清理** `xingce_backup_*.db` 命名的文件，不会碰
`scripts/sync_corpus.py` 写在库旁边的 `xingce_backup_before_sync_*.db`
（同步前备份，见 §5）。

### Windows 任务计划（每日 03:30）

```powershell
schtasks /Create /TN "xingce-ai daily backup" /SC DAILY /ST 03:30 ^
  /TR "powershell -NoProfile -ExecutionPolicy Bypass -File D:\deepseek-chat\xingce-ai\scripts\backup_db.ps1"
```

### Linux cron

```cron
30 3 * * * cd /opt/xingce-ai && /opt/xingce-ai/backend/.venv/bin/python scripts/backup_db.py --keep-days 14 --include-config >> /var/log/xingce-backup.log 2>&1
```

Docker 部署时同样可用（库在 named volume `xingce-data` 里）：
`docker exec xingce-ai-api python /app/scripts/backup_db.py --db /app/data/xingce.db --out-dir /app/data/backups --keep-days 14`（scripts/ 未烧进镜像时先 `docker cp`，或用 scheduler 容器的 `/opt/scripts` 挂载）。

## 3. 恢复

`scripts/restore_db.py`：

```powershell
# 1) 先停服务（Windows 本机：停 uvicorn/任务计划；Docker：docker compose stop api worker scheduler）
# 2) 恢复（默认有交互确认，需输入 RESTORE）
backend\.venv\Scripts\python.exe scripts\restore_db.py backend\backups\xingce_backup_20261211_033000.db
# 非交互（脚本/测试用）：
backend\.venv\Scripts\python.exe scripts\restore_db.py <backup.db> --target <目标路径> --yes
```

行为：
1. 先对备份文件做 `integrity_check`（坏备份直接拒绝）；
2. 打印备份中 `users / user_answers / wrong_questions / favorites / questions` 行数供核对；
3. 交互确认（输入 `RESTORE`；`--yes` 跳过，仅供自动化）；
4. **现有库改名保留**为 `xingce_pre_restore_<stamp>.db`（可回退），不覆盖删除；
5. 恢复后删除目标库残留的旧 `-wal/-shm`，再做一次 `integrity_check`；
6. 提示重启服务并冒烟测试登录 + 一次练习流程。

**必须先停服务**：WAL 模式下带写入方恢复会产生分叉的 -wal 文件。

## 4. 与语料同步（sync_corpus.py）的一致性

`scripts/sync_corpus.py:224` 在每次导入新语料前自动执行
`xingce_backup_before_sync_<stamp>.db`（写在正式库旁）。该备份与本手册的
每日备份互补：同步前备份保护「导入事故」，每日备份保护「日常灾难」。
本任务的 `backup_db.py` 保留策略不会清理同步前备份（文件名不同、目录不同）。

## 5. Docker / scheduler 容器

`deploy/docker-compose.yml` 的 `scheduler` 服务设置
`XINGCE_SYNC_ENABLED=true` 后周期运行 `sync_corpus.py`（自带 pre-backup，
与本手册 §4 完全一致）。每日备份建议仍在宿主机执行（§2 的任务计划/cron），
或以 `docker exec` 方式调用。

## 6. 已验证的备份↔恢复闭环（证据）

测试日期 2026-12-11；全程在临时目录 `D:\deepseek-chat\xingce-ai\.tmp-backup-test`
进行（已清理），**未触碰正式库 `backend/data/xingce.db`**。
完整输出：[task06-backup-test-evidence.txt](task06-backup-test-evidence.txt)。

- 备份：40.54 MiB 副本 → `xingce_backup_20261211_154445.db`，`integrity_check: ok`，exit 0
- 恢复：`restore_db.py --yes` → `restored.db`，恢复前后两次 `integrity_check: ok`，exit 0
- 独立复核：`integrity_check: ok`；`questions=3370` 行、`question_versions=3564` 行与源一致（`users/user_answers/wrong_questions/favorites` 在该副本中为 0 行——该副本是语料冒烟库，无用户数据；生产库恢复后行数核对走 §3 第 2 步的预览输出）
- 保留策略：伪造 20 天前的备份文件，`--keep-days 14` 重跑后被正确删除
