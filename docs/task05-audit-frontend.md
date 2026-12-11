# 专项任务05 — 管理后台前端审计报告

- **审计员**：t05-audit-fe（只读审计，未修改任何源码）
- **仓库**：`D:\deepseek-chat\xingce-ai`（前端 `frontend/`，Vue3 + Naive UI + Vite）
- **审计日期**：2026-12-11
- **方法**：逐文件阅读 `frontend/src/views/admin/*.vue`，交叉核对 `frontend/src/api/*.ts` 调用与 `backend/app/api/v1/router.py` 实际路由（后端全量 grep 无遗漏），并实测 typecheck / vitest。

---

## 0. 实测数字（先给结论）

| 项目 | 命令 | 结果 |
|---|---|---|
| 类型检查 | `cd frontend && npx vue-tsc --noEmit` | **exit code 0，0 error**（PASS） |
| 单元测试 | `cd frontend && npx vitest run` | **13 个测试文件 / 96 个用例全部通过**，耗时 39.40s |
| 管理端页面测试覆盖 | — | **0 个 admin 页面测试**。`tests/` 下 13 个 spec 全是用户端（AI 助手/错题本/题库筛选/守卫等）；仅 `tests/router-config.spec.ts:50-54` 断言了"管理端路由均带 `meta.admin` 且以 `/admin` 分组"，**没有任何 mock 断言 admin 页面调用了哪些 API** |

> 关键含义：**typecheck 与单测全绿，但绿得没有意义** —— 96 个用例没有一条覆盖 `views/admin/`。下方 7 个"假数据/假按钮/404 端点"缺陷全部逃过了 CI，因为前端对每个新端点都写了 `catch` 兜底（详见各页判定），异常被静默吞掉。

**判定统计（15 个页面）**：PASS 8 / PARTIAL 5 / FAIL 2。

---

## 1. 核对表

> "调用的 API"一列标注 ✅=后端存在且契约一致，❌=后端不存在（404），⚠️=存在但契约不一致。

| # | 功能（任务05 要求） | 页面文件:行 | 调用的 API | 判定 | 缺口 |
|---|---|---|---|---|---|
| 1 | 数据源管理（主仓库/Fork/上游/分支/基准 commit） | `frontend/src/views/admin/RepositoriesView.vue:460`（页面头）、`:334-345`（loadSources） | `adminApi.repos()` ✅ (`RepositoriesView.vue:325`)；`adminApi.listSources()` ❌ `/admin/sources` | **PARTIAL** | 仓库列表/注册/同步真实可用；**"数据源"分区恒空**（`:339-341` 明确注释 "Endpoint may not exist yet — leave the section empty"），主仓库/Fork/上游/分支/基准 commit 全部无后端支撑 |
| 2 | 手动同步（dry-run + 正式） | `RepositoriesView.vue:425-445`（runSync） | `adminApi.syncRepo(id, dryRun)` ✅ `/admin/repos/{id}/sync?dry_run=`；`adminApi.syncSource(id, dryRun)` ❌ | **PASS** | 双按钮"仅预检(dry_run)/正式同步"`:624-625` 真实发请求；source 分支因 #1 永不可达 |
| 3 | **定时同步** | `RepositoriesView.vue:84,106,241,471` | **无任何 API 调用** | **FAIL** | 仅 `localStorage.setItem(AUTO_SYNC_KEY, ...)`（`:106`）存了个开关；`:471` 自认"定时同步开关保存在本地设置中，实际调度由后端服务控制"，但**后端全仓 grep 无 scheduler/cron/定时配置端点**（唯一命中 `router.py:555` 是蒸馏任务的一句文案）。纯前端占位 |
| 4 | 同步历史 | `frontend/src/views/admin/SyncHistoryView.vue:195-208` | `adminApi.syncHistory()` ✅ `/admin/syncs`（后端 `router.py:505` 返回裸 list，与前端 `SyncHistory[]` 一致） | **PASS** | 状态/起止时间/真实耗时（`:115-121`）/commit/error 齐全；URL query 双向同步（`:68-99`）；空错载态齐全（`:244-246`）。仅无逐条明细（见 #5） |
| 5 | 变更明细（新增/修改/删除/移动） | `frontend/src/views/admin/SyncView.vue:358-384`（loadDiff）；`frontend/src/views/admin/UpdateReportsView.vue:205-237`（详情弹窗） | `adminApi.syncDiff({source_id,...})` ⚠️ params 错（见 §3-14）；`adminApi.updateReports()` ⚠️ 返回 PageOut | **PARTIAL** | ① SyncView 传 `source_id`（`:367`），后端只认 `repo_id`（`router.py:562`）→ **静默回落到"第一个仓库"的 diff，选中的仓库被忽略，且不报错**；② UpdateReport 详情仅 `countCell` 拍平 counts（`:217`），**无 moved/deleted 维度、无逐条目列表**；③ `:166` "查看差异"按钮只 `message.info` 跳页（`:154-156`），不发请求 |
| 6 | 蒸馏任务列表（6 状态） | `frontend/src/views/admin/DistillationView.vue:248-269` | `adminApi.listTasks({status,qid})` ❌ `/admin/tasks/list`；**catch 兜底到** `adminApi.distillTasks()` ✅ `/admin/distill`（`:256-262`） | **PARTIAL** | 页面能出数据，但走的是"404 后降级"路径；6 个状态卡 `:218-223` 全为 **0**（`:238-246` 用 `Promise.allSettled` + 每状态各打一次 404，失败即置 0）；降级后 `normaliseLegacyTask`（`:271-283`）把 `retry_count` **硬编码为 0**、`created_at: null` → 重试次数/耗时列永远空 |
| 7 | 重试次数 / 耗时 / 错误 | `DistillationView.vue:280-281`（硬编码 retry_count=0） | 同上 | **PARTIAL** | 错误列可用（legacy 有 error）；**重试次数恒 0、耗时无字段** |
| 8 | 单任务 重试/暂停/恢复/取消 | `DistillationView.vue:285-300`（runAction）、`:203-211`（按钮） | `retryTask` ❌`/admin/tasks/{id}/retry`、`pauseTask` ❌、`resumeTask` ❌、`cancelTask` ❌（后端实为 `/admin/distill/tasks/{task_id}/retry|pause|resume|cancel`，`router.py:631/638/645/652`） | **FAIL** | 4 个按钮全部 404，`message.error('任务操作失败')`（`:296`）。**UI 上按钮可点、无 disabled 保护**，用户会以为操作成功过 |
| 9 | 单题重处理 | `DistillationView.vue:356`（submitReprocess） | `adminApi.reprocessByQid()` ❌ `/admin/tasks/reprocess-by-qid`（后端 `/admin/distill/reprocess`，`router.py:659`） | **FAIL** | 弹窗+表单+loading 全套齐全，提交必 404 |
| 10 | **批量**暂停/恢复/取消 | `DistillationView.vue:180-213`（仅行内按钮） | — | **FAIL** | **完全没有批量能力**：无 `type="selection"` 列、无 `checked-row-keys`、无批量工具条。需求"批量暂停/恢复/取消"零实现 |
| 11 | 蒸馏结果 / "待审核"队列 | `frontend/src/views/admin/KnowledgeReviewView.vue:105-117`（load）、`:124-138`（review） | `pendingKnowledge()` ❌ `/admin/knowledge/pending`；`reviewKnowledge()` ❌ `/admin/knowledge/{vid}/review` | **FAIL** | 两个端点后端全仓 grep **均无**。页面永远停在 `ErrorState`（`:171`），审核通过/驳回（`:74-99`、`:215-218`）必 404。**这是"待审核队列"唯一的专用页面，等于该需求整体未交付** |
| 12 | 知识卡审核 | `frontend/src/views/admin/KnowledgeCardsView.vue:246-247`、`:149-151` | **`reviewNotReady()` 只弹 warning，不发请求** | **PARTIAL** | 新建卡片真实（`knowledgeApi.createCard` ✅ `:171`）；但"通过/驳回"是 `message.warning('审核接口待后端实现')` 纯占位，`:203-205` 顶部 alert 自认后端缺 `PATCH /knowledge/cards/{id}` |
| 13 | 考点聚合页 | `frontend/src/views/admin/AdminKnowledgeView.vue:201-212`、`:224-254` | `knowledgeApi.listPoints()` ✅ `/knowledge/points`（`router.py:424`，裸 list）；`createPoint()` ✅ `:429`（AdminDep 守卫） | **PASS** | 考点树（`orderedNodes:92-129` 防环 DFS）、筛选、新建表单校验齐全。**但只是"考点树管理器"，无聚合统计/热度/去重视图**，也无编辑/删除 |
| 14 | 更新报告页 | `frontend/src/views/admin/UpdateReportsView.vue:135-147` | `adminApi.updateReports()` ⚠️ 后端 `router.py:603-607` 返回 `PageOut{items,total,page,page_size}`，前端 `:140` `Array.isArray(result) ? result : []` → **恒空数组** | **PARTIAL** | 端点存在但**契约不一致导致页面永久空态**（`:192` 空态文案自认"后端 /admin/update-reports 未返回数据"）；顶部 4 张统计卡恒 0 |
| 15 | 发布 / 待发布版本页（含自动校验） | `frontend/src/views/admin/PublishView.vue:163-255` | `publishBatches()` ⚠️ PageOut vs `PublishBatch[]`（`:167-168` 同样恒空）；`validatePublish()` ❌ `GET /admin/publish/{id}/validate`（后端只有 `POST /admin/publish/validate?batch_id=`，`:617`，**方法+路径双错**）；`publishBatch()` ❌ `POST /admin/publish/{id}/publish`（后端 `POST /admin/publish?batch_id=`，`:624`）；`buildPublish()` ❌ 后端无 `/admin/publish/build` | **FAIL** | 4 个动作端点 **4/4 全部不通**；"自动校验结果"面板（`:316` loading-state、`validation` 渲染）永远拿不到数据 |
| 16 | 模型管理 | `frontend/src/views/admin/ModelsView.vue:79-89`、`:124-140`、`:152-197` | `adminModelsApi.list/create/update/remove/test` ✅ 全部命中 `router.py:671/679/685/691/697` | **PASS** | 增删改+启停+连通性测试全部真实发请求；密钥只回显 `api_key_masked`（`:209-234`）；表单校验 `:71-75`；空错载态齐全 |
| 17 | Prompt 版本管理 | `frontend/src/views/admin/PromptsView.vue:99-233` | `list()` ✅`:705`、`versions(name)` ✅`:710`、`create()` ✅`:715`、`remove(id)` ✅`:720`、**`preview(name,qid)` ✅ `POST /admin/prompts/{name}/preview`（`router.py:727-730` 确实存在）** | **PASS** | 分组归类（`:71-91`）、自动版本号 vN+1（`:132-136`）、试运行真实调模型并回显 latency/sample（`:359-378`）。缺"版本对比/回滚"（非强制项） |
| 18 | 系统日志 | `frontend/src/views/admin/LogsView.vue:106-139` | `adminLogsApi.list()` ✅ `/admin/logs`（读 `result.items/total`，与 `AdminLogListOut` 一致）；`summary()` ✅ `/admin/logs/summary` | **PASS** | 级别多选/关键词/分页/展开 context/级别统计卡全真实；URL query 双向同步；空错载态齐全。**全仓契约最干净的一页** |
| 19 | 系统仪表盘（附带） | `frontend/src/views/admin/AdminDashboardView.vue:117-167` | `adminStats()` ✅ `/admin/stats`；`rebuildSearch()` ✅ `POST /admin/search/rebuild`；`distillProcess()` ✅ `POST /admin/distill/process`；`dashboardApi.health()` ✅ | **PASS** | 8 张统计卡 + 2 个真实写操作 + 快捷入口 |
| 20 | 系统设置（附带） | `frontend/src/views/admin/SettingsView.vue:25-57` | `adminSettingsApi.get/patch` ✅ `router.py:758/763` | **PASS** | 唯一可写项"允许管理员自助注册"真实 PATCH，失败回滚（`:53`） |
| 21 | 题库管理（附带） | `frontend/src/views/admin/AdminQuestionsView.vue:212-273` | `questionsApi.list()` ✅；`adminApi.distillEnqueue()` ✅ `/admin/distill/enqueue`（`:517`）；降级读 `distillTasks('pending')` ✅ | **PASS** | 入蒸馏队列真实发请求并发 toast；难度/状态明确标注为"仅当前页前端过滤"（`:109`、`:331`），诚实无欺骗 |

### 路由与权限守卫

| 检查项 | 证据 | 判定 |
|---|---|---|
| 15 个管理页全部注册 | `frontend/src/router/index.ts:130-224`（`/admin` 父路由 + 15 个子路由，含 `admin-publish`、`admin-update-reports`、`admin-knowledge-review`） | **PASS** |
| 管理员权限守卫 | `router/index.ts:236` `router.beforeEach`；`:253` `const needsAdmin = to.matched.some(r => r.meta.admin)`；`:254` `if (needsAdmin && !store.isAdmin)` → 拦截 | **PASS** |
| 每个子路由都带 `meta.admin` | `:132,139,145,151,157,163,169,175,181,187,193,199,205,211,217,223` 全部 `admin: true`；`tests/router-config.spec.ts:50-54` 有断言 | **PASS** |
| 后端二次校验（不依赖前端守卫） | 所有 `/admin/*` 端点签名均带 `admin: AdminDep`；`/knowledge/points` POST、`/knowledge/cards` POST 也带 `AdminDep` | **PASS** |

---

## 2. 真实缺口清单（P1 → P3）

### P1（需求项整体不可用，必须修）

**P1-1 "待审核"队列后端端点缺失** — `KnowledgeReviewView.vue:109,128` 调用的 `GET /admin/knowledge/pending`、`POST /admin/knowledge/{vid}/review` 后端不存在，页面 100% 停在 ErrorState。
- 修复：`backend/app/api/v1/router.py` 新增两路由（列表 + 审核，`AdminDep` 守卫），复用 `knowledge_service`；前端把 catch 中 `ApiError.status === 404` 单列为"后端未实现"提示。
- 规模：后端 **M**（2 端点 + service 方法约 80 行）；前端 **S**（无需改调用）。

**P1-2 发布链路 4 个端点全不通** — `PublishView.vue:167/192/220/241`。校验用 `GET /admin/publish/{id}/validate`（后端是 `POST /admin/publish/validate?batch_id=`）；发布用 `POST /admin/publish/{id}/publish`（后端是 `POST /admin/publish?batch_id=`）；构建端点 `/admin/publish/build` 根本不存在；批次列表还叠加 PageOut 契约错。
- 修复：前端改 `validatePublish` → `POST /admin/publish/validate` body/query `batch_id`；`publishBatch` → `POST /admin/publish?batch_id=&validator=`；后端补 `POST /admin/publish/build`；`load()` 改读 `result.items`。
- 规模：前端 **S**（`api/admin.ts:168-179` 四个函数，约 20 行）；后端 **M**（build 端点 + service）。

**P1-3 蒸馏任务的全部"写操作"与批量能力缺失** — 单任务 retry/pause/resume/cancel 四端点路径错（`/admin/tasks/{id}/*` vs `/admin/distill/tasks/{task_id}/*`），单题重处理路径错，**批量操作零实现**（`DistillationView.vue:180-213` 无 selection 列）。
- 修复：① `api/admin.ts:110-141` 五个函数改真实路径；② 列表加 `type: 'selection'` + `checkedRowKeys` + 批量工具条（暂停/恢复/取消三按钮，用 `Promise.allSettled` 并发调单任务端点并汇总 toast）；③ 后端若需原子批量，加 `POST /admin/distill/tasks/batch`。
- 规模：前端 **M**（约 120 行）；后端 **S**（可选批量端点）。

**P1-4 `sync/diff` 参数名不一致导致"静默错仓库"** — `SyncView.vue:366-371` 传 `source_id`，`router.py:562` 只收 `repo_id`；FastAPI 忽略未知 query → `repo_id=None` → `:568` 回落 `select(...).order_by(id)` **第一个仓库**。用户在下拉里选仓库 B，看到的却是仓库 A 的差异，**不报错、无提示**，属数据正确性事故。
- 修复：`api/admin.ts:187-193` 参数名 `source_id` → `repo_id`；`SyncView.vue:366` 同步改；后端对"未识别的疑似 repository 参数"建议加显式校验或把 `repo_id` 设为必填。
- 规模：**S**（3 行）。

### P2（功能残缺 / 数据假）

**P2-1 PageOut 契约不一致导致两个页面永久空态** — `GET /admin/update-reports`（`router.py:603-607` → `_page(...)`）、`GET /admin/publish/batches`（`:610-614` → `_page(...)`）均返回 `{items,total,page,page_size}`，但 `UpdateReportsView.vue:140` 与 `PublishView.vue:168` 都写 `Array.isArray(result) ? result : []` → **恒空**。这是"更新报告页"和"发布页"看起来没数据的直接原因（会被误判为"后端没数据"）。
- 修复：两处改为 `result.items ?? []`；建议抽 `unwrapList<T>()` 工具统一处理"裸数组 | PageOut"两种形状（`LogsView.vue:116-122` 已有正确写法可参考）。
- 规模：**S**（约 15 行）。

**P2-2 定时同步是假的** — `RepositoriesView.vue:84/106/241/471`：仅 localStorage 开关，后端无调度器、无 schedule 配置端点。
- 修复：后端加 `GET/PATCH /admin/sync/schedule`（cron 表达式 + enabled，落库或运行时配置）+ 后台任务；前端把 localStorage 换成真实 GET/PATCH；否则应**直接删掉该列与开关**，避免"看起来支持"。
- 规模：后端 **L**（调度器 + 配置持久化）；前端 **S**。若砍需求则规模 **S**。

**P2-3 数据源管理（`/admin/sources`）整块无后端** — `RepositoriesView.vue:334-345` 静默吞 404，主仓库/Fork/上游/分支/基准 commit 无任何展示。
- 修复：后端 `GET /admin/sources`、`POST /admin/sources/{id}/sync`（可先基于 `GithubRepository` 投影，补 `role/branch/base_commit/upstream` 字段）；前端保留现有 UI 即可。
- 规模：后端 **M**；前端 **S**。

**P2-4 蒸馏列表降级后字段造假** — `DistillationView.vue:271-283` `normaliseLegacyTask` 把 `retry_count` 写死 0、`created_at` 写死 null → "重试次数"和"耗时"两列在降级路径下永远空/0。状态卡 6 个计数也因 404 全为 0（`:238-246`）。
- 修复：把主路径改为真实 `/admin/distill?status=`（一次请求全量后前端分桶计数，替代 6 次 404）；后端 `/admin/distill` 的返回补齐 `retry_count`、`started_at/finished_at`、`duration_ms`；删掉 `normaliseLegacyTask` 的硬编码默认值，字段缺失就渲染 `—`。
- 规模：后端 **S**（序列化补 3 字段）；前端 **M**（约 60 行）。

**P2-5 知识卡"通过/驳回"按钮不发请求** — `KnowledgeCardsView.vue:149-151` 仅 `message.warning`。
- 修复：后端补 `PATCH /knowledge/cards/{id}`（status: draft/published/pending_review）；前端实现 `reviewCard()`。在补齐前应把按钮 `disabled` 并加 tooltip，而不是可点击后弹"待后端实现"。
- 规模：后端 **S**；前端 **S**。

**P2-6 变更明细缺"删除/移动"维度** — `UpdateReportsView.vue:205-237` 只渲染 counts 汇总与 impact，无逐条目新增/修改/删除/移动列表。
- 修复：后端 update-report 详情返回 `added/modified/deleted/moved` 四个明细数组（或前端改为复用 `sync/diff` 的 per-file 结果渲染）；前端加明细表格。
- 规模：后端 **M**、前端 **M**。

### P3（体验 / 一致性 / 工程质量）

**P3-1 后端存在两代并行 API，语义重叠易再次跑偏** — `/admin/syncs`(`:505`) vs `/admin/sync/history`(`:965`)；`/admin/distill`(`:510`，裸 list) vs `/admin/distill/tasks`(`:970`，PageOut)；`/admin/distill/enqueue`(`:517`) vs `POST /admin/distill/tasks`(`:977`)。
- 建议：明确一版为规范（推荐 `/admin/distill/tasks` 系列），另一代标注 `deprecated=True`，并在前端只调规范版。
- 规模：**S**。

**P3-2 缺"查看差异"按钮是占位** — `UpdateReportsView.vue:154-156` `openSyncView()` 只弹 info。
- 建议：改为 `router.push({name:'admin-sync', query:{repo, base, head}})`，SyncView 从 query 恢复（SyncView 已有 URL 同步基础设施可复用）。
- 规模：**S**。

**P3-3 管理端零测试覆盖** — `frontend/tests/` 13 个 spec 无一涉及 `views/admin/`。本轮 7 个"假按钮/404 端点"缺陷全部逃过 CI。
- 建议：新增 `tests/admin-api-contract.spec.ts`，用 msw/axios mock 对 `api/admin.ts` 的**每个**导出函数断言其 `method+path`，并与后端 OpenAPI（`/openapi.json`）做快照比对 —— 一次投入即可长期拦截"前端调了不存在的端点"。
- 规模：**M**（约 200 行，价值最高的一项工程改进）。

**P3-4 考点页无编辑/删除、无聚合视图** — `AdminKnowledgeView.vue` 仅 list + create。
- 建议：补 `PATCH/DELETE /knowledge/points/{id}` 与对应 UI；聚合统计（每考点题目数/卡片数/错题率）加只读卡片。
- 规模：后端 **M**、前端 **M**。

**P3-5 Prompt 无版本对比/回滚** — `PromptsView.vue` 只能新增/查看/删除。
- 建议：加双版本 diff 视图与"回滚到该版本"（把旧内容作为新版本再提交）。
- 规模：前端 **M**。

---

## 3. API 契约不一致项（逐一）

> 后端全部挂在 `prefix="/api/v1"`（`backend/app/main.py:74`），下表省略公共前缀。后端行号均指 `backend/app/api/v1/router.py`。

| # | 前端调用（文件:行） | 后端实际（router.py:行） | 差异性质 | 后果 |
|---|---|---|---|---|
| 1 | `GET /admin/tasks/list` — `api/admin.ts:111` | 无；等价 `GET /admin/distill`(`:510`) / `GET /admin/distill/tasks`(`:970`) | **路径不存在** | 404；`DistillationView.vue:256-262` catch 后降级到 `/admin/distill` 才有数据 |
| 2 | `POST /admin/tasks/{id}/retry` — `api/admin.ts:116` | `POST /admin/distill/tasks/{task_id}/retry`(`:631`) | **路径不存在** | 按钮 404，`message.error` |
| 3 | `POST /admin/tasks/{id}/pause` — `api/admin.ts:121` | `POST /admin/distill/tasks/{task_id}/pause`(`:638`) | **路径不存在** | 同上 |
| 4 | `POST /admin/tasks/{id}/resume` — `api/admin.ts:126` | `POST /admin/distill/tasks/{task_id}/resume`(`:645`) | **路径不存在** | 同上 |
| 5 | `POST /admin/tasks/{id}/cancel` — `api/admin.ts:131` | `POST /admin/distill/tasks/{task_id}/cancel`(`:652`) | **路径不存在** | 同上 |
| 6 | `POST /admin/tasks/reprocess-by-qid` — `api/admin.ts:140` | `POST /admin/distill/reprocess`(`:659`) | **路径不存在** | 单题重处理 404 |
| 7 | `GET /admin/knowledge/pending` — `api/admin.ts:145` | 无（全仓 grep 无命中） | **端点缺失** | 待审核队列页面永久 ErrorState |
| 8 | `POST /admin/knowledge/{version_id}/review` — `api/admin.ts:154` | 无 | **端点缺失** | 通过/驳回必失败 |
| 9 | `GET /admin/publish/{id}/validate` — `api/admin.ts:173` | `POST /admin/publish/validate?batch_id=`(`:617`) | **方法 + 路径双错** | 校验必失败，"自动校验结果"面板永久空 |
| 10 | `POST /admin/publish/{id}/publish` — `api/admin.ts:178` | `POST /admin/publish?batch_id=&validator=`(`:624`) | **路径 + 参数载体错**（路径参 vs query） | 发布必失败 |
| 11 | `POST /admin/publish/build` — `api/admin.ts:168` | 无 | **端点缺失** | "构建批次"必失败 |
| 12 | `GET /admin/publish/batches` — `api/admin.ts:159` | `GET /admin/publish/batches`(`:610`) 存在，但返回 `PageOut`(`:614` → `_page`) | **响应形状错**（对象 vs 数组） | `PublishView.vue:168` 恒空数组 |
| 13 | `GET /admin/sources` — `api/admin.ts:197` | 无 | **端点缺失** | 数据源分区恒空 |
| 14 | `POST /admin/sources/{id}/sync?dry_run=` — `api/admin.ts:202` | 无 | **端点缺失** | source 同步分支不可达 |
| 15 | `GET /admin/sync/diff?source_id=&base_commit=&head_commit=` — `api/admin.ts:187-193`、调用点 `SyncView.vue:366-371` | `GET /admin/sync/diff?repo_id=&base_commit=&head_commit=`(`:558-565`) | **参数名不一致**（source_id vs repo_id） | **最隐蔽**：FastAPI 忽略未知参数 → `repo_id=None` → `:568` 回落第一个仓库；选中仓库被静默忽略，无报错 |
| 16 | `GET /admin/update-reports` — `api/admin.ts:183` 期望 `UpdateReport[]` | 存在(`:603`)，返回 `PageOut`(`:607`) | **响应形状错** | `UpdateReportsView.vue:140` 恒空数组 |
| 17 | `GET /admin/repos` — `api/admin.ts:27` | 存在(`:481`) | ✅ 一致 | — |
| 18 | `POST /admin/repos` — `api/admin.ts:40` | 存在(`:486`) | ✅ 一致 | — |
| 19 | `POST /admin/repos/{id}/sync?dry_run=` — `api/admin.ts:45` | 存在(`:497`，`{repo_id}/sync` + `dry_run`) | ✅ 一致 | — |
| 20 | `GET /admin/syncs` — `api/admin.ts:50` | 存在(`:505`)，**裸 list** | ✅ 一致 | — |
| 21 | `GET /admin/distill?status=` — `api/admin.ts:55` | 存在(`:510`)，裸 list，含 `qid`/`limit` | ✅ 一致 | — |
| 22 | `POST /admin/distill/enqueue` — `api/admin.ts:66` | 存在(`:517`) | ✅ 一致 | — |
| 23 | `POST /admin/distill/process` — `api/admin.ts:71` | 存在(`:530`，返回 `{scheduled:true,...}`) | ✅ 方法/路径一致，返回体前端只取 `processed`（`:160` 会 undefined） | 低危：toast 数字可能为空 |
| 24 | `POST /admin/search/rebuild` — `api/admin.ts:76` | 存在(`:476`) | ✅ 一致 | — |
| 25 | `GET /admin/stats` — `api/admin.ts:22` | 存在(`:459`) | ✅ 一致 | — |
| 26 | `GET /knowledge/points` — `api/knowledge.ts:6` | 存在(`:424`)，裸 list | ✅ 一致 | — |
| 27 | `POST /knowledge/points/cards/relations` — `api/knowledge.ts:26,33,47` | 存在(`:429/439/449`)，均 `AdminDep` | ✅ 一致（后端有管理员守卫） | — |
| 28 | `GET /admin/models` 系列 — `api/adminConfig.ts` → `ModelsView.vue:83,133,124,197,168` | 存在(`:671/679/685/691/697`) | ✅ 全一致 | — |
| 29 | `GET /admin/prompts`、`GET /admin/prompts/{name}`、`POST /admin/prompts`、`DELETE /admin/prompts/{id}`、`POST /admin/prompts/{name}/preview` — `PromptsView.vue:103/123/165/191/227` | 存在(`:705/710/715/720/`**`:727-730`**) | ✅ 全一致（**preview 确实存在**，此前疑点已排除） | — |
| 30 | `GET /admin/logs`、`GET /admin/logs/summary` — `LogsView.vue:110,134` | 存在(`:736/750`)，返回 `AdminLogListOut{items,total}` 与前端一致 | ✅ 全一致 | — |
| 31 | `GET /admin/settings`、`PATCH /admin/settings` — `SettingsView.vue:29,45` | 存在(`:758/763`) | ✅ 一致 | — |

**契约不一致小结**：31 条核对中 **14 条不一致**（6 条路径不存在、3 条端点完全缺失、2 条响应形状错、2 条方法/参数载体错、1 条参数名错）；17 条一致。不一致集中在**任务05 新增的蒸馏/审核/发布/数据源四组**（`api/admin.ts:107-203` 这段 "Task 05" 区间），而 `api/admin.ts:20-105` 的既有区间与 `api/adminConfig.ts` 全部干净 —— 说明 Task05 前端是**先按设想的 API 写完 UI，后端未同步落地**。

---

## 4. 证据复现命令

```powershell
# 类型检查
cd D:\deepseek-chat\xingce-ai\frontend; npx vue-tsc --noEmit    # exit 0

# 单测
cd D:\deepseek-chat\xingce-ai\frontend; npx vitest run          # 13 files / 96 tests pass

# 后端全部 admin 端点
cd D:\deepseek-chat\xingce-ai\backend
Select-String -Path app\api\v1\router.py -Pattern '@router\.(get|post|put|patch|delete)\("/admin'

# 证明缺失端点（均应无输出）
Get-ChildItem app -Recurse -File -Filter *.py |
  Select-String -Pattern '"/admin/sources|admin/sources|/admin/tasks|reprocess-by-qid|knowledge/pending'
```

---

## 5. 总体结论

- **基础设施扎实**：15 页全部注册且带 `meta.admin` 守卫（`router/index.ts:130-224`、`:253-254`），后端每个 `/admin/*` 都有 `AdminDep` 二次校验；空态/错误态/loading 态在 15 个页面里 **15/15 都有**（`EmptyState`/`ErrorState`/`NSkeleton` 组合），URL query 双向同步做得很规范。
- **真实可用**（8 页）：日志、模型、Prompt、系统设置、同步历史、仪表盘、考点树、题库管理 —— 这些页面**真调 API、真发请求、契约一致**。
- **核心交付缺口**（2 页 FAIL）：**待审核队列**与**发布/校验**这两条需求主线的前后端契约完全没对上，加上蒸馏任务的 4 个写操作与全部批量能力、数据源管理、定时同步 —— 任务05 的"任务管理后台"在**写路径（审核/发布/暂停/恢复/取消/重试/重处理）上几乎全不可用**，读路径靠 catch 降级勉强能看。
- **最危险的不是 404 而是静默**：`sync/diff` 的 `source_id`/`repo_id` 参数名错（§3-15）会让用户看到**另一个仓库**的差异且毫无提示；`PublishView`/`UpdateReportsView` 的 PageOut 形状错会让页面显示"暂无数据"，把契约 bug 伪装成"后端没数据"。建议优先用 P3-3 的契约测试把这批问题一次性钉死。
