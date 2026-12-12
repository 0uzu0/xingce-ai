import { api } from './index'
import type {
  AdminStats,
  AdminTask,
  DistillTask,
  KnowledgeCard,
  KnowledgePoint,
  KnowledgeRelation,
  PageOut,
  PendingKnowledge,
  PublishBatch,
  PublishResult,
  PublishValidation,
  RepoInfo,
  KnowledgeImpactReport,
  SourceInfo,
  SyncApplyResult,
  SyncDiffReport,
  SyncHistory,
  SyncReport,
  SyncRunDueResponse,
  SyncScheduleEntry,
  UpdateReport,
} from '@/types/api'

/* ───────────────────────── PageOut normalisation ───────────────────────── */

/**
 * Normalise any list payload into the backend `PageOut` envelope
 * `{items, total, page, page_size}`.
 *
 * The admin endpoints are inconsistent in practice: some return `PageOut`,
 * some return a bare array, and a few legacy ones wrap the list in
 * `data`/`results`. A page that only handles `{items: []}` silently renders
 * "暂无数据" when the backend returns an array (and vice versa), which is
 * exactly the class of bug this helper removes: every list endpoint goes
 * through here, so both shapes are accepted.
 */
export function unwrapPage<T>(payload: unknown): PageOut<T> {
  if (Array.isArray(payload)) {
    return { items: payload as T[], total: payload.length, page: 1, page_size: payload.length }
  }
  if (payload && typeof payload === 'object') {
    const obj = payload as Record<string, unknown>
    const candidate = [obj.items, obj.data, obj.results, obj.list].find((value) => Array.isArray(value))
    const items = Array.isArray(candidate) ? (candidate as T[]) : []
    const total = toNumber(obj.total)
    const page = toNumber(obj.page)
    const pageSize = toNumber(obj.page_size) ?? toNumber(obj.pageSize)
    return {
      items,
      total: total ?? items.length,
      page: page ?? 1,
      page_size: pageSize ?? items.length,
    }
  }
  return { items: [], total: 0, page: 1, page_size: 0 }
}

/** Same as {@link unwrapPage} but returns only the rows (for bare-array endpoints). */
export function unwrapList<T>(payload: unknown): T[] {
  return unwrapPage<T>(payload).items
}

function toNumber(value: unknown): number | null {
  if (typeof value === 'number' && Number.isFinite(value)) return value
  if (typeof value === 'string' && value.trim() !== '' && Number.isFinite(Number(value))) return Number(value)
  return null
}

/** GET a `PageOut` endpoint and normalise the envelope. */
async function pagedGet<T>(url: string, params?: Record<string, unknown>): Promise<PageOut<T>> {
  const payload = await api.get<unknown>(url, params)
  return unwrapPage<T>(payload)
}

/** Drop `undefined` / `null` / empty-string values so axios never sends `?qid=undefined`. */
function compact(params: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = {}
  Object.entries(params).forEach(([key, value]) => {
    if (value === undefined || value === null || value === '') return
    out[key] = value
  })
  return out
}

/* ───────────────────────────── dashboard ───────────────────────────── */

/** GET /admin/stats → 后台统计 */
export function adminStats(): Promise<AdminStats> {
  return api.get<AdminStats>('/admin/stats')
}

/* ───────────────────────────── repositories ───────────────────────────── */

/** GET /admin/repos → 仓库列表（默认不含已归档；includeArchived=true 时包含） */
export function repos(includeArchived = false): Promise<RepoInfo[]> {
  const suffix = includeArchived ? '?include_archived=true' : ''
  return api.get<RepoInfo[]>(`/admin/repos${suffix}`)
}

export interface RegisterRepoPayload {
  name?: string
  full_name?: string
  url: string
  branch?: string
  role?: string
  parent_repository_id?: number | null
  upstream_full_name?: string | null
  auto_sync_enabled?: boolean
  sync_interval_minutes?: number
  source_dir?: string
}

/** POST /admin/repos → 注册仓库 */
export function registerRepo(payload: RegisterRepoPayload): Promise<RepoInfo> {
  return api.post<RepoInfo>('/admin/repos', payload)
}

/** POST /admin/repos/{id}/sync → 同步仓库（dry_run 走 query 参数） */
export function syncRepo(repoId: number, dryRun = false): Promise<SyncReport> {
  return api.post<SyncReport>(`/admin/repos/${repoId}/sync?dry_run=${dryRun}`)
}

export interface UpdateRepoPayload {
  branch?: string
  role?: string
  enabled?: boolean
  parent_repository_id?: number | null
  upstream_full_name?: string | null
  auto_sync_enabled?: boolean
  sync_interval_minutes?: number
}

/** PATCH /admin/repos/{id} → 修改分支/血缘/定时同步设置（Task-05） */
export function updateRepo(repoId: number, payload: UpdateRepoPayload): Promise<RepoInfo> {
  return api.patch<RepoInfo>(`/admin/repos/${repoId}`, payload)
}

export interface RepoLifecycleResult {
  id: number
  action: 'archived' | 'deleted' | 'restored'
  message: string
  usage?: { sync_history: number; source_files: number }
}

/** DELETE /admin/repos/{id} → 归档（默认）或彻底删除（hard=true，仅限无子记录时） */
export function deleteRepo(repoId: number, hard = false): Promise<RepoLifecycleResult> {
  return api.delete<RepoLifecycleResult>(`/admin/repos/${repoId}?hard=${hard}`)
}

/** POST /admin/repos/{id}/restore → 恢复已归档仓库 */
export function restoreRepo(repoId: number): Promise<RepoLifecycleResult> {
  return api.post<RepoLifecycleResult>(`/admin/repos/${repoId}/restore`)
}

/** GET /admin/sync/schedule → 各仓库定时同步状态（是否到期、下次到期时间） */
export function syncSchedule(): Promise<SyncScheduleEntry[]> {
  return api.get<SyncScheduleEntry[]>('/admin/sync/schedule')
}

/** POST /admin/sync/run-due → 立即执行所有到期仓库的同步 */
export function runDueSync(): Promise<SyncRunDueResponse> {
  return api.post<SyncRunDueResponse>('/admin/sync/run-due')
}

/**
 * GET /admin/knowledge/impact?qids=... → 知识变更影响分析（含 Markdown 报告）。
 * 无 qid 时后端返回 400，调用方需先选择题目。
 */
export function knowledgeImpact(qids: string[]): Promise<KnowledgeImpactReport> {
  return api.get<KnowledgeImpactReport>('/admin/knowledge/impact', {
    qids: qids.filter((qid) => qid.trim() !== '').join(','),
  })
}

/* ───────────────────────────── distill ───────────────────────────── */

/**
 * GET /admin/distill?status= → 旧版蒸馏任务列表（裸数组）。
 * @deprecated 新代码请使用 {@link listTasks}（`/admin/distill/tasks`，PageOut）。
 */
export function distillTasks(status = 'pending'): Promise<DistillTask[]> {
  return api.get<DistillTask[]>('/admin/distill', { status })
}

export interface DistillEnqueuePayload {
  qid?: string
  question_id?: number
  priority?: number
}

/** POST /admin/distill/enqueue → 入队蒸馏任务 */
export function distillEnqueue(payload: DistillEnqueuePayload): Promise<DistillTask> {
  return api.post<DistillTask>('/admin/distill/enqueue', payload)
}

/** POST /admin/distill/process → 处理蒸馏任务 */
export function distillProcess(): Promise<{ processed?: number; [key: string]: unknown }> {
  return api.post<{ processed?: number; [key: string]: unknown }>('/admin/distill/process')
}

/* ───────────────────────────── search / knowledge write ───────────────────────────── */

/** POST /admin/search/rebuild → 重建检索索引 */
export function rebuildSearch(): Promise<{ message?: string; [key: string]: unknown }> {
  return api.post<{ message?: string; [key: string]: unknown }>('/admin/search/rebuild')
}

/** POST /knowledge/points → 新建知识点 */
export function createPoint(
  payload: { name: string; description?: string; subject?: string; level?: number; parent_id?: number | null },
): Promise<KnowledgePoint> {
  return api.post<KnowledgePoint>('/knowledge/points', payload)
}

/** POST /knowledge/cards → 新建知识卡片 */
export function createCard(
  payload: { point_id: number; title: string; content: string; status?: string },
): Promise<KnowledgeCard> {
  return api.post<KnowledgeCard>('/knowledge/cards', payload)
}

/** POST /knowledge/relations → 新建知识关联 */
export function createRelation(
  payload: {
    from_point_id?: number | null
    to_point_id?: number | null
    from_question_id?: number | null
    to_question_id?: number | null
    relation_type: string
    weight?: number | null
  },
): Promise<KnowledgeRelation> {
  return api.post<KnowledgeRelation>('/knowledge/relations', payload)
}

/* ───────── Task 05: admin distill tasks ───────── */

/**
 * GET /admin/distill/tasks?status=&qid=&limit= → 统一任务列表。
 * Backend returns `PageOut`; the envelope is normalised (bare arrays accepted).
 */
export function listTasks(params?: {
  status?: string
  qid?: string
  limit?: number
}): Promise<PageOut<AdminTask>> {
  const query = compact({
    status: params?.status === 'all' ? undefined : params?.status,
    qid: params?.qid,
    limit: params?.limit,
  })
  return pagedGet<AdminTask>('/admin/distill/tasks', query)
}

/** POST /admin/distill/tasks/{task_id}/retry → 重试任务. */
export function retryTask(taskId: number | string): Promise<DistillTask> {
  return api.post<DistillTask>(`/admin/distill/tasks/${taskId}/retry`)
}

/** POST /admin/distill/tasks/{task_id}/pause → 暂停任务. */
export function pauseTask(taskId: number | string): Promise<DistillTask> {
  return api.post<DistillTask>(`/admin/distill/tasks/${taskId}/pause`)
}

/** POST /admin/distill/tasks/{task_id}/resume → 恢复任务. */
export function resumeTask(taskId: number | string): Promise<DistillTask> {
  return api.post<DistillTask>(`/admin/distill/tasks/${taskId}/resume`)
}

/** POST /admin/distill/tasks/{task_id}/cancel → 取消任务. */
export function cancelTask(taskId: number | string): Promise<DistillTask> {
  return api.post<DistillTask>(`/admin/distill/tasks/${taskId}/cancel`)
}

/**
 * POST /admin/distill/tasks/{task_id}/approve → 人工通过待审核任务.
 * 通过后任务转为 success 并立即聚合知识卡（新版本待发布审核）。
 */
export function approveTask(taskId: number | string, note?: string): Promise<DistillTask> {
  return api.post<DistillTask>(`/admin/distill/tasks/${taskId}/approve`, {
    note: note && note.trim() ? note.trim() : null,
  })
}

/** POST /admin/distill/tasks/{task_id}/reject → 人工驳回待审核任务（不聚合知识卡）. */
export function rejectTask(taskId: number | string, note?: string): Promise<DistillTask> {
  return api.post<DistillTask>(`/admin/distill/tasks/${taskId}/reject`, {
    note: note && note.trim() ? note.trim() : null,
  })
}

export interface ReprocessPayload {
  qid: string
  question_version_id?: number
}

/** POST /admin/distill/reprocess → 指定题重新处理（body `{qid, question_version_id?}`）. */
export function reprocessByQid(payload: ReprocessPayload): Promise<DistillTask | DistillTask[]> {
  return api.post<DistillTask | DistillTask[]>('/admin/distill/reprocess', compact(payload as unknown as Record<string, unknown>))
}

/* ───────── Task 05: knowledge review ───────── */

/**
 * GET /admin/knowledge/pending?limit=50 → 待审核知识版本（裸数组，统一解包）。
 */
export function pendingKnowledge(limit = 50): Promise<PendingKnowledge[]> {
  return api
    .get<unknown>('/admin/knowledge/pending', { limit })
    .then((payload) => unwrapList<PendingKnowledge>(payload))
}

/**
 * POST /admin/knowledge/{version_id}/review → 审核通过/驳回。
 * Body is `{action, note}`; the response is the updated pending row.
 */
export function reviewKnowledge(
  versionId: number | string,
  action: 'approve' | 'reject',
  note?: string,
): Promise<PendingKnowledge> {
  const body: { action: 'approve' | 'reject'; note: string | null } = {
    action,
    note: note && note.trim() ? note.trim() : null,
  }
  return api.post<PendingKnowledge>(`/admin/knowledge/${versionId}/review`, body)
}

/* ───────── Task 05: publish ───────── */

/** GET /admin/publish/batches → 发布批次列表（PageOut，统一解包）. */
export function publishBatches(): Promise<PageOut<PublishBatch>> {
  return pagedGet<PublishBatch>('/admin/publish/batches')
}

export interface BuildPublishPayload {
  question_ids?: number[]
  note?: string
}

/** POST /admin/publish/build → 构建发布批次（body `{question_ids?, note?}`）. */
export function buildPublish(payload: BuildPublishPayload = {}): Promise<PublishBatch> {
  const body = compact({
    question_ids: payload.question_ids && payload.question_ids.length > 0 ? payload.question_ids : undefined,
    note: payload.note,
  })
  return api.post<PublishBatch>('/admin/publish/build', body)
}

/** GET /admin/publish/{batch_id}/validate → 校验批次（逐项结果）. */
export function validatePublish(batchId: number | string): Promise<PublishValidation> {
  return api.get<PublishValidation>(`/admin/publish/${batchId}/validate`)
}

/** POST /admin/publish/{batch_id}/publish → 发布批次. */
export function publishBatch(batchId: number | string): Promise<PublishResult> {
  return api.post<PublishResult>(`/admin/publish/${batchId}/publish`)
}

/* ───────── Task 05: sync ───────── */

/** GET /admin/update-reports → 更新报告列表（PageOut，统一解包）. */
export function updateReports(): Promise<PageOut<UpdateReport>> {
  return pagedGet<UpdateReport>('/admin/update-reports')
}

/** GET /admin/sync/history → 同步历史（PageOut，统一解包）. */
export function syncHistory(): Promise<PageOut<SyncHistory>> {
  return pagedGet<SyncHistory>('/admin/sync/history')
}

export interface SyncDiffParams {
  repo_id?: number
  base_commit?: string
  head_commit?: string
}

/** GET /admin/sync/diff?repo_id=&base_commit=&head_commit= → 同步差异（参数名是 repo_id）. */
export function syncDiff(params: SyncDiffParams = {}): Promise<SyncDiffReport> {
  return api.get<SyncDiffReport>('/admin/sync/diff', compact(params as Record<string, unknown>))
}

export interface SyncApplyPayload {
  repo_id: number
  base_commit?: string
  head_commit?: string
  enqueue?: boolean
  archive_missing?: boolean
}

/** POST /admin/sync/apply → 应用差异（写库 + 生成发布批次）. */
export function syncApply(payload: SyncApplyPayload): Promise<SyncApplyResult> {
  const body = compact(payload as unknown as Record<string, unknown>)
  return api.post<SyncApplyResult>('/admin/sync/apply', body)
}

/**
 * GET /admin/sources → 数据源列表（主仓库/Fork/上游/分支/基准 Commit）。
 * 后端目前没有该端点，调用方必须容忍 404（见 RepositoriesView）。
 */
export function listSources(): Promise<SourceInfo[]> {
  return api.get<SourceInfo[]>('/admin/sources')
}

/** POST /admin/sources/{id}/sync → 数据源同步（dry-run 可选；后端暂无该端点）. */
export function syncSource(id: number, dryRun = false): Promise<SyncReport> {
  return api.post<SyncReport>(`/admin/sources/${id}/sync?dry_run=${dryRun}`)
}

/** 在已有 /admin/repos/{id}/sync 基础上包装，保留向后兼容. */
export function syncRepoWithDryRun(repoId: number, dryRun = false): Promise<SyncReport> {
  return syncRepo(repoId, dryRun)
}
