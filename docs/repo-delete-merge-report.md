# 仓库「真删除」+ 数据源合并 + 同步写锁修复（v0.3.2）

## 1. 用户的疑问：数据源和仓库列表是不是重复的？

**是，完全是同一份数据。**

| 页面区块 | 调用的接口 | 后端实现 |
| --- | --- | --- |
| 仓库列表 | `GET /api/v1/admin/repos` | `admin_repos()` → `github_service.list_repositories()` |
| 数据源（含 Fork/上游/基准 Commit） | `GET /api/v1/admin/sources` | `admin_sources()` → **同一个** `github_service.list_repositories()` |

两个接口读的是同一张表 `github_repositories`，投影字段只有细微差别（数据源多返回了 `parent_repository_id` / `upstream_full_name` 两个字段）。截图里两张表各 2 行、名称/URL/分支/角色完全一致，就是重复渲染的结果。

**处理**：前端删掉「数据源」整块卡片，合并进「仓库列表」；后端保留 `/admin/sources` 作为别名端点（第三方脚本/书签不会因此 404），但不再是独立功能。

## 2. 「删除」现在是真的删除了

v0.3.1 之前（以及 v0.3.1 的默认行为）点「删除」只是**归档**：`is_archived=True`，行还在库里，只是在列表中隐藏，并且必须"没有同步历史/来源文件"才能彻底删除——这正是用户反馈"点删除还在、恢复也没用"的原因。

现在：

- `DELETE /admin/repos/{repo_id}` **默认真删除**，一个事务里依次清理：
  1. `sync_changes`（该仓库全部同步历史下的变更明细）
  2. `sync_history`（同步历史）
  3. `source_files`（来源文件登记）
  4. `github_repositories.parent_repository_id`（子仓库血缘置空，靠 `upstream_full_name` 字符串保留可读信息）
  5. `github_repositories` 自身
- 题库数据（`questions` / `exam_papers` / `question_occurrences`）、练习、答题、错题、收藏**完全不受影响**：题目/试卷行本身不引用仓库表，`source_files` 只是"某仓库同步来过哪个文件"的登记，删掉登记不会删题目。
- 需要保留审计记录的场合仍可用 `DELETE /admin/repos/{repo_id}?archive=true`（软删），并用 `POST /admin/repos/{repo_id}/restore` 恢复。
- 前端确认弹窗改为明确的破坏性提示，`archive`/`restore`/`hardDelete` 三个函数与按钮全部移除，行操作只剩 **立即同步 / 设置 / 删除**。

## 3. 生产日志里的 `database is locked` 也一起修了

用户贴的 500：

```
sqlalchemy.exc.OperationalError: (sqlite3.OperationalError) database is locked
[SQL: INSERT INTO sync_history (repository_id, commit_sha, status, started_at, finished_at, error) VALUES (?, ?, ?, ?, ?, ?)]
```

根因不是"删除"而是**同步把写锁持有到了 git 克隆/拉取期间**：`sync_repository()` 先 `db.add(SyncHistory(status="running"))` 再 `db.flush()`，接着执行 `git clone/fetch`（可能几十秒到几分钟），整个事务一直开着。SQLite 同一时刻只允许一个写者，于是 worker、scheduler、另一个 admin 请求在 `busy_timeout=10000` 到期后直接抛 `database is locked`。

修复：

- `sync_repository()` 在 `db.add(history)` 之后立刻 `db.commit()`，把 "running" 行落库并**释放写锁**，再去做 git 操作；
- 异常分支改为 `db.commit()`（原来只有 `flush()`，调用方回滚后历史会永远停在 `running`，错误信息丢失）；
- 新增测试 `test_sync_repository_releases_the_write_lock_before_git_work` 断言：git 步骤开始时 session 不在事务中（`in_transaction() is False`），且 git 失败后历史行落库为 `failed` 并带上错误原因。

## 4. 变更清单

| 文件 | 变更 |
| --- | --- |
| `backend/app/services/github_service.py` | 新增 `delete_repository()`；`sync_repository()` 的 `flush` → `commit`，失败分支 `flush` → `commit` |
| `backend/app/api/v1/router.py` | `DELETE /admin/repos/{repo_id}` 默认真删除（`archive=true` 才是软删），去掉 409 守卫；`DELETE /admin/sources/{source_id}` 转发 `archive` |
| `frontend/src/views/admin/RepositoriesView.vue` | 删除「数据源」卡片与相关状态/加载/列定义；行操作去掉归档分支；删除确认弹窗改真删除 |
| `backend/tests/test_admin_repo_lifecycle.py` | 重写为 6 条（真删除/级联清理/题库不受影响/父子血缘/软删仍可用/fork 可同步主分支/404） |
| `backend/tests/test_sync_git.py` | 新增写锁释放与失败落库测试 |
| `docs/api.md` | 补充 `DELETE /admin/repos/{repo_id}` 语义与 `/admin/sources` 别名说明 |
| `backend/app/main.py`、`deploy/.env.example` | 版本号 → `0.3.2` / `v0.3.2`，随后 `0.3.3` / `v0.3.3` |

## 4.1 顺带交付：试卷列表可按年份/地区/科目筛选（v0.3.3）

`GET /api/v1/papers` 原来只能翻页，题库涨到几百套卷子后基本没法用。现在支持：

- `year`（1900-2999，越界返回 422）、`region`、`subject`，三者可任意组合；
- `q` 按标题模糊匹配（大小写不敏感）；
- 分页同时接受 `page`+`page_size`（原契约）与 `limit`+`offset`（同时给出时以 `limit/offset` 为准），老调用方无需改动；
- 仍然只返回 `status=active` 的试卷。

新增 `backend/tests/test_papers_list.py`（6 条）：默认只列 active、年份/地区/科目组合过滤、非法年份 422、标题搜索、`limit/offset` 别名、`page/page_size` 兼容。

## 5. 验证

- 后端：`pytest -q` **190 passed, 0 failed**（新增写锁测试 1 条、重写生命周期 6 条、新增试卷筛选 6 条）。
- 前端：`vue-tsc --noEmit` 0 错误；`vitest run` **129 passed**；`vite build` 成功。
- CI：`v0.3.2`（38cbb91）与 `v0.3.3`（6b4478f）两次 Release 工作流全部 success，镜像已推到 GHCR。

## 6. 升级方式（NAS）

```bash
cd /path/to/xingce-ai/deploy
sed -i 's/^XINGCE_VERSION=.*/XINGCE_VERSION=v0.3.3/' .env
docker compose pull
docker compose up -d
```

`docker compose up -d` 会重建 api/worker/scheduler/web 四个容器；`xingce-data` 卷不受影响（题库、账号、答题记录都在里面）。升级后在「仓库管理」页对不需要的仓库点删除，就是真删除（连同它的同步历史与来源文件登记），不会再出现"删不掉、恢复没用"的情况。
