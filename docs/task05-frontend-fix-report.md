# 专项任务05 · 管理后台前端接线修复报告

> 范围：`frontend/` 下的管理后台前端接线。未改动 `backend/`、`deploy/`、`.github/`，未新增任何 npm 依赖。
> 依据：`docs/task05-audit-frontend.md` §2 缺口清单 / §3 P1 修复清单 / §4 复现命令，以及本任务给定的**最终后端契约**。

## 0. 验证结果（全绿）

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 类型检查 | `npx vue-tsc --noEmit` | **EXIT=0，0 error** |
| 单元测试 | `npx vitest run` | **14 文件 / 129 用例全部通过**（修复前 96 → 新增 33，仅增不减） |
| 生产构建 | `$env:TMP="D:\deepseek-chat\.tmp-build"; $env:TEMP=$env:TMP; npx vite build` | **EXIT=0，✓ built in 9.50s**（仅有 chunk > 500 kB 的体积提示，与本次改动无关） |
| e2e | Playwright | **跳过**：本机未下载浏览器，按任务要求不联网安装（详见 §6） |

## 1. 改动文件清单

| 文件 | 性质 |
| --- | --- |
| `frontend/src/api/admin.ts` | 重写（330 行）：路径/方法/参数全部按最终契约，统一 PageOut 解包 |
| `frontend/src/views/admin/SyncView.vue` | 修 `source_id`→`repo_id`，差异加载态/空态/错误态、应用差异二次确认 |
| `frontend/src/views/admin/RepositoriesView.vue` | 删除 localStorage 假「定时同步开关」，改为部署层 scheduler 静态说明；仓库/来源同步不再靠启发式判断 |
| `frontend/src/views/admin/DistillationView.vue` | 重写：4 个单任务端点修正、404 不再静默、新增批量操作（串行 + 进度 + 失败汇总） |
| `frontend/src/views/admin/PublishView.vue` | 重写：build → validate → publish 三段式 + 逐项校验明细 + 发布二次确认 |
| `frontend/src/views/admin/KnowledgeReviewView.vue` | 重写：按真实字段渲染、approve/reject 带 note、操作后刷新、空队列文案 |
| `frontend/src/views/admin/SyncHistoryView.vue` | `syncHistory()` 改为解包 `.items` |
| `frontend/src/views/admin/UpdateReportsView.vue` | `updateReports()` 改为解包 `.items`（原先 `Array.isArray` 判空导致空态伪装） |
| `frontend/tests/api-contract.spec.ts` | 新增：33 个契约测试、~90 条断言 |
| `docs/task05-frontend-fix-report.md` | 本报告 |

## 2. 逐页修复说明

### 2.1 `src/api/admin.ts` —— 契约层（唯一出口）

- `unwrapPage<T>()`（`admin.ts:36`）：把 `{items,total,page,page_size}` / 裸数组 / `{data:[...]}` / `{results:[...]}` / `{list:[...]}` / `null` 统一成 `PageOut<T>`；缺 `total/page/page_size` 时回落为「数组长度 / 第 1 页 / 长度」。**这是消除「暂无数据」伪装的关键**：以前 `Array.isArray(x) ? x : []` 会把 PageOut 信封当成空数组。
- `unwrapList<T>()`（`admin.ts:58`）：数组型端点（knowledge pending / repos / sources）同样兼容两种形状。
- `pagedGet<T>()` 内部统一走 `unwrapPage`；`compact()` 丢弃 `undefined/null/''`，保证「无参数时不发送 `status=all` 之类占位」。
- 各端点行号：`listTasks` 183、`retryTask` 197、`pauseTask` 202、`resumeTask` 207、`cancelTask` 212、`reprocessByQid` 222、`pendingKnowledge` 231、`reviewKnowledge` 241、`publishBatches` 256、`buildPublish` 266、`validatePublish` 275、`publishBatch` 280、`syncHistory` 292、`syncDiff` 303、`syncApply` 316、`syncSource` 330。
- 导出参数类型（供页面复用，避免页面里手拼参数）：`SyncDiffParams`（**`repo_id`**）、`SyncApplyPayload`、`BuildPublishPayload`、`ReprocessPayload`、`RegisterRepoPayload`、`DistillEnqueuePayload`。

### 2.2 `src/views/admin/SyncView.vue` —— 最危险 bug

- `SyncView.vue:390`：差异请求参数由 `source_id` 改为 **`repo_id`**（类型 `adminApi.SyncDiffParams`）。修复前后端收不到仓库标识，会静默回落到第一个仓库 → 对着错误的仓库做 diff/apply。
- `SyncView.vue:365` `onRepoChange()`：切换仓库时清空旧 diff/head commit、用 `repo.last_sync_commit` 预填 base commit，再自动拉差异，避免「上一个仓库的差异结果」残留。
- `SyncView.vue:384-404` `loadDiff()`：新增 `diffLoading`（`SyncView.vue:86`）与 `diffError`；未选仓库直接 `message.warning('请先选择仓库')` 并清空，不再发请求；失败时渲染 `error-state` + 重试，不再静默。
- 模板：仓库下拉 `@update:value="onRepoChange"`（`SyncView.vue:514`）；「加载差异」按钮 `:disabled="!selectedRepoId"`（`:610`）；加载态 `SyncView.vue:631`；空态文案区分「未选择仓库，请先在上方选择要同步的仓库」/「本次没有差异数据（基准与目标 commit 一致）」/「点击加载差异」（`:637`）。
- 新增「应用差异（写库）」：`applyDiff()`（`SyncView.vue:409`）走 `POST /admin/sync/apply`（payload `{repo_id, base_commit, head_commit, enqueue, archive_missing}`），经 `ConfirmDialog` 二次确认（`:716`、`:724`），完成后刷新 diff / history / repos；失败在页面 `n-alert` 展示。

### 2.3 `src/views/admin/RepositoriesView.vue` —— 删除假「定时同步开关」

- 删除整段 localStorage 假状态：`AUTO_SYNC_KEY` / `loadAutoSyncSettings()` / `persistAutoSyncSettings()` / `updateAutoSync()` 以及仅服务于假开关的 `sourceEnabled()`；`NSwitch`、`NInputNumber` 的 import 一并移除。
- 仓库表「启用」「定时同步」两列合并为一列只读展示：`NTag('由部署层 scheduler 控制')`（`RepositoriesView.vue:190-197`）。
- 新增只读说明卡（`RepositoriesView.vue:410-419`）：明确「定时同步由部署层 scheduler 控制（`XINGCE_SYNC_ENABLED` / `XINGCE_SYNC_INTERVAL_SECONDS`）」，并写明「后端目前没有 `/admin/scheduler` 类端点，因此这里只做说明，不再保存任何 localStorage 假状态」。常量集中在 `schedulerInfo`（`RepositoriesView.vue:83`）。
- 顺带修掉「同步对象靠猜」：`openSync(target, kind: 'repo' | 'source')`（`RepositoriesView.vue:333`）显式传 kind，`runSync` 按 kind 调用 `adminApi.syncSource` / `adminApi.syncRepo`（`:370-371`），不再用字段存在性启发式判断。
- `syncHistory()` 解包 `.items`（`RepositoriesView.vue:284`）。

### 2.4 `src/views/admin/DistillationView.vue` —— 任务操作 + 批量

- 4 个单任务操作统一走 `callAction()`（`DistillationView.vue:334-337`）：`retryTask/pauseTask/resumeTask/cancelTask` → `POST /admin/distill/tasks/{id}/{retry|pause|resume|cancel}`；旧 `/admin/tasks/{id}/*` 已废弃。
- **失败不再静默**：`describeError()`（`:157`）把 404 明确渲染为「接口不存在（404）：…」，其它为「HTTP {status}：…」；单任务失败写入 `actionError`（`:73`）并在页面顶部 `n-alert` 常驻（`:572-573`），同时 `message.error`。
- 列表统一走 `listTasks()`（`:286` 统计、`:313` 表格），删除 `/admin/distill` 旧数组端点回落与 `normaliseLegacyTask` 兼容层——数据形状只认一份契约。
- **批量操作**：表格新增 `{ type: 'selection', fixed: 'left' }` 列（`:167`）+ `checked-row-keys`；批量暂停/恢复/取消按钮（`:528/:538/:548`）调用 `runBatch(action)`（`:358`）：**串行 `await` 逐个调用单任务端点**（后端没有批量端点，串行也避免打爆后端），带 `n-progress`（`:559`）、`batchDone/batchTotal`、失败汇总列表 `batchFailures`（`:379-386`、`:566-567`），完成后清空选中并刷新列表。
- 「指定题重处理」改为 `reprocessByQid({qid, question_version_id?})`（`:456`）→ `POST /admin/distill/reprocess`。

### 2.5 `src/views/admin/PublishView.vue` —— build → validate → publish 三段

- 列表：`publishBatches()` 解包 PageOut（`PublishView.vue:210`），`total` 用于统计卡与「共 N 个批次」，不再把信封当空数组。
- 构建：`buildPublish({question_ids?, note?})`（`:323`），题目 ID 支持逗号/换行/中文逗号混排解析；空列表时**不发送** `question_ids` 键。
- 校验：构建成功后**自动**执行一次 `validatePublish(id)`（`:238`），并打开详情弹窗展示逐项结果。
- 校验明细：`validationRows()`（`:92`）把后端可能的 `checks`（数组或映射）、`items`、`errors`、`warnings` 归一为 `{label, ok: true|false|null, message}`，模板按「通过/失败/提示」三色 tag 逐项渲染（`:412-440`），并附「原始校验响应」可折叠 JSON，避免契约再漂移时前端整块白屏。
- 发布：`preparePublish()`（`:253`）先确保拿到校验结果，再弹 `ConfirmDialog`（`:474`），确认文案 `publishConfirmText`（`:264`）包含「校验通过 / 校验未通过（N 项问题）/ 尚未获得校验结论」；确认后 `publishBatch(id)`（`:286`），后端返回 `ok === false` 时把 `message/errors` 展示出来（不再「点了没反应」）。

### 2.6 `src/views/admin/KnowledgeReviewView.vue` —— 按真实字段渲染

- 列按契约字段：`version_id`（+`version_no`）、`card_title`（缺省回落 `card_id`）、`point_name`、`source_qid`、`model / prompt_version`、`content_preview`、`status`、`created_at`（列定义 `:73-140`）；详情弹窗用 `n-descriptions` 全量展示 + 内容预览（`:230-250`）。
- 审核：`openReview(item, 'approve'|'reject')`（`:160`）打开带 **note 输入**的弹窗，`submitReview()`（`:167`）调用 `reviewKnowledge(version_id, action, note?)` → `POST /admin/knowledge/{version_id}/review` body `{action, note}`（note 为空时传 `null`），**成功后 `await load()` 刷新列表**（`:181`）。
- 空队列文案：**「暂无待审核知识版本」**（`:217`）；加载/错误态分别用 `loading-state` / `error-state`（可重试）。
- 列表来源 `pendingKnowledge(50)`（`:146`）→ `GET /admin/knowledge/pending?limit=50`，数组端点走 `unwrapList`。

### 2.7 其他 PageOut 端点

- `SyncHistoryView.vue:200`：`rows.value = (await adminApi.syncHistory()).items`。
- `UpdateReportsView.vue:140`：`reports.value = result.items`（原 `Array.isArray(result) ? result : []` 会把 PageOut 判成空）。

## 3. API 契约对照表（旧 → 新）

| # | 能力 | 修复前（前端实际调用） | 修复后（最终契约） | 位置 |
| --- | --- | --- | --- | --- |
| 1 | 任务列表 | `GET /admin/tasks/list`（裸数组） | `GET /admin/distill/tasks?status=&limit=` → PageOut | `admin.ts:183` |
| 2 | 重试 | `POST /admin/tasks/{id}/retry` | `POST /admin/distill/tasks/{id}/retry` | `admin.ts:197` |
| 3 | 暂停 | `POST /admin/tasks/{id}/pause` | `POST /admin/distill/tasks/{id}/pause` | `admin.ts:202` |
| 4 | 恢复 | `POST /admin/tasks/{id}/resume` | `POST /admin/distill/tasks/{id}/resume` | `admin.ts:207` |
| 5 | 取消 | `POST /admin/tasks/{id}/cancel` | `POST /admin/distill/tasks/{id}/cancel` | `admin.ts:212` |
| 6 | 按题重处理 | `POST /admin/tasks/reprocess-by-qid` body `{qid, question_version_id?}` | `POST /admin/distill/reprocess` 同 body | `admin.ts:222` |
| 7 | 待审核知识 | `GET /admin/knowledge/pending?limit=50`（字段名不符：`qid/title/content`） | 同 URL，字段改为 `version_id/card_id/point_name/card_title/version_no/status/source_qid/model/prompt_version/created_at/content_preview` | `admin.ts:231`、`types/api.ts:665` |
| 8 | 审核 | `POST /admin/knowledge/{id}/review`（无统一 body / 无 note 输入） | `POST /admin/knowledge/{version_id}/review` body `{action:"approve"\|"reject", note}` → 返回同元素 | `admin.ts:241` |
| 9 | 构建发布 | `POST /admin/publish/build`（未串校验） | 同 URL，body `{question_ids?, note?}` → PublishBatch，随后自动 `validate` | `admin.ts:266` |
| 10 | 校验 | 前端缺失（构建后直接发布） | `GET /admin/publish/{batch_id}/validate` | `admin.ts:275` |
| 11 | 发布 | 前端缺失/直发 | `POST /admin/publish/{batch_id}/publish` | `admin.ts:280` |
| 12 | 批次列表 | `GET /admin/publish/batches` 当数组用 | 同 URL → **PageOut**（解包） | `admin.ts:256` |
| 13 | 同步历史 | `GET /admin/sync/history` 当数组用 | 同 URL → **PageOut**（解包） | `admin.ts:292` |
| 14 | 同步差异 | `GET /admin/sync/diff?source_id=&…` | `GET /admin/sync/diff?repo_id=&base_commit=&head_commit=`（**`repo_id`**） | `admin.ts:303`、`SyncView.vue:390` |
| 15 | 应用差异 | `GET /admin/sync/apply`（**错误的 method**） | `POST /admin/sync/apply` body `{repo_id, base_commit?, head_commit?, enqueue?, archive_missing?}` | `admin.ts:316`、`SyncView.vue:409` |
| 16 | 更新报告 | `GET /admin/update-reports` 当数组用 | 同 URL → PageOut | `admin.ts:287` |

> 兼容策略：`unwrapPage/unwrapList` 同时接受 PageOut 与裸数组，因此后端灰度期两种形状都不会导致「暂无数据」假空态；契约测试对两条分支都做了断言。

## 4. 契约测试覆盖矩阵（`frontend/tests/api-contract.spec.ts`，33 用例 / ~90 断言）

实现方式：`vi.spyOn(http, 'request')`（mock 出站 axios 实例）+ `mockResolvedValue({ data } as never)`，用 `lastRequest()` 取实际 `method/url/params/data`，逐条断言。

| 契约端点 | 用例 | 断言重点 |
| --- | --- | --- |
| `GET /admin/stats` | 1 | method+url |
| `GET /admin/repos` | 1 | url |
| `POST /admin/repos` | 1 | method + body 透传 |
| `POST /admin/repos/{id}/sync?dry_run=` | 1 | method + url + dry_run 布尔 |
| `GET /admin/distill/tasks` | 4 | `status/qid/limit` 走 query；无参数不发 `status=all`；**PageOut 解包**；**裸数组解包** |
| `POST /admin/distill/tasks/{id}/{retry\|pause\|resume\|cancel}` | 1（4 断言） | 4 条路径逐一断言 |
| `POST /admin/distill/reprocess` | 2 | 只带 `qid` / 带 `question_version_id` |
| `POST /admin/distill/enqueue` | 1 | method+url |
| `GET /admin/knowledge/pending?limit=50` | 3 | 默认 limit=50；裸数组按契约字段返回；PageOut 形状也兼容 |
| `POST /admin/knowledge/{version_id}/review` | 2 | `approve` → body `{action, note:null}`；`reject` → note 已 trim |
| `GET /admin/publish/batches` | 2 | PageOut 解包；裸数组兼容 |
| `POST /admin/publish/build` | 2 | body `{question_ids, note}`；空参数 → 空对象 |
| `GET /admin/publish/{batch_id}/validate` | 1 | method+url |
| `POST /admin/publish/{batch_id}/publish` | 1 | method+url |
| `GET /admin/sync/history` | 1 | PageOut 解包 |
| `GET /admin/sync/diff` | 2 | **参数名必须是 `repo_id`（显式断言不存在 `source_id`）**；只传 repo_id 时不带空 commit |
| `POST /admin/sync/apply` | 1 | method 为 POST + body 三字段 |
| `GET /admin/update-reports` | 1 | PageOut 解包 |
| `GET /admin/sources` / `POST /admin/sources/{id}/sync` | 2 | url + method（404 由页面容忍） |
| `unwrapPage` / `unwrapList` | 3 | PageOut、裸数组、`{data:[]}`、`null`；缺省 total/page 回落 |

## 5. 仍不支持的交互 / 已知取舍

1. **后端无批量端点**：批量暂停/恢复/取消由前端**串行**逐个调用单任务端点实现（`DistillationView.vue:358`），进度条按「已完成/总数」推进；后端若将来提供批量端点，替换 `runBatch` 内部实现即可（调用面已集中在 `callAction`）。
2. **后端无 `/admin/scheduler` 端点**：定时同步状态只能做**静态说明**（环境变量名 + 由部署层控制），页面不提供任何开关，也不写 localStorage。若后端后续暴露调度状态端点，把 `schedulerInfo` 换成一次 GET 即可。
3. **批量操作无回滚**：串行执行中途失败不会回滚已成功的任务，只在失败汇总里逐条列出（id + 原因），由使用者决定是否重试。
4. **发布校验结论依赖后端字段**：`validationOk()` 依次尝试 `ok/valid/passed`，都缺失时按 `errors` 是否为空判断；两者都缺则显示「已校验/未明确结论」并给出原始 JSON，不做臆测。
5. **`GET /admin/sources` 可能 404**：来源列表按「可选能力」处理（`RepositoriesView` 容忍失败并隐藏来源卡），契约测试只锁定 url/method。

## 6. 复现命令与 e2e 说明

```powershell
cd frontend
npx vue-tsc --noEmit      # 0 error
npx vitest run            # 129 passed（96 基线 + 33 新增）
$env:TMP="D:\deepseek-chat\.tmp-build"; $env:TEMP=$env:TMP; npx vite build   # ✓ built in ~9.5s
```

- 构建必须带 `TMP/TEMP` 变通：本机 `%TEMP%` 存在 ACL 问题，vite/esbuild 写临时文件会失败，指向 `D:\deepseek-chat\.tmp-build` 后可正常构建。
- **Playwright e2e 未执行**：本机未下载浏览器二进制，按任务要求不联网安装，故跳过（前端交互已由 33 个契约测试 + 129 个单测覆盖到请求层与渲染层）。
