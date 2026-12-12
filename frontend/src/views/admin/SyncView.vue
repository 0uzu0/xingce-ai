<script setup lang="ts">
import { computed, h, onMounted, onUnmounted, ref } from 'vue'
import {
  NAlert,
  NButton,
  NDataTable,
  NDescriptions,
  NDescriptionsItem,
  NProgress,
  NRadioButton,
  NRadioGroup,
  NSelect,
  NTag,
  useMessage,
  type DataTableColumns,
} from 'naive-ui'
import * as adminApi from '@/api/admin'
import { ApiError } from '@/api'
import type { RepoInfo, SyncDiffFile, SyncDiffItem, SyncDiffReport, SyncHistory, SyncReport } from '@/types/api'
import PageHeader from '@/components/common/PageHeader.vue'
import DataCard from '@/components/common/DataCard.vue'
import DataTable from '@/components/common/DataTable.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import LoadingState from '@/components/common/LoadingState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { formatDate, formatDuration } from '@/utils/format'

const SYNC_CACHE_KEY = 'xingce:last-sync-report'
const SYNC_STEPS = [
  '检查远端 commit…',
  '解析题库文件…',
  '差异比对…',
  '按 qid 增量写入…',
  '触发题目蒸馏…',
  '生成知识卡…',
  '重建检索索引…',
  '一致性检查…',
  '生成同步报告…',
] as const

interface CachedSyncReport {
  repoId: number
  repoName: string
  dryRun: boolean
  savedAt: string
  report: SyncReport
}

interface DiffRow {
  qid: string
  change_type: string
  fields: string
  from_path: string
  to_path: string
  added: string
  modified: string
  answer: string
  explanation: string
  image: string
  dir_moved: string
}

interface DiffFileRow {
  path: string
  change_type: string
  file_hash: string
}

const message = useMessage()

const repos = ref<RepoInfo[]>([])
const reposLoading = ref(true)
const reposError = ref('')
const selectedRepoId = ref<number | null>(null)
const mode = ref<'dry-run' | 'apply'>('dry-run')

const syncing = ref(false)
const report = ref<SyncReport | null>(null)
const reportLabel = ref('')

const history = ref<SyncHistory[]>([])
const historyLoading = ref(true)
const historyError = ref('')

const diffLoading = ref(false)
const diffError = ref('')
const diff = ref<SyncDiffReport | null>(null)
const baseCommit = ref('')
const headCommit = ref('')
const diffLoaded = ref(false)

const applying = ref(false)
const showApply = ref(false)
const applyError = ref('')

const stepIndex = ref(0)
let stepTimer: ReturnType<typeof setInterval> | null = null

const repoOptions = computed(() => repos.value.map((repo) => ({ label: `${repo.name}（${repo.branch}）`, value: repo.id })))
const selectedRepo = computed(() => repos.value.find((repo) => repo.id === selectedRepoId.value) ?? null)

function statusTag(status: string) {
  const map: Record<string, { type: 'success' | 'error' | 'info' | 'warning' | 'default'; label: string }> = {
    success: { type: 'success', label: '成功' },
    failed: { type: 'error', label: '失败' },
    running: { type: 'info', label: '进行中' },
    blocked: { type: 'warning', label: '已阻断' },
  }
  const item = map[status] ?? { type: 'default' as const, label: status || '未知' }
  return h(NTag, { size: 'small', type: item.type, bordered: false }, { default: () => item.label })
}

const historyColumns: DataTableColumns<SyncHistory> = [
  { title: '时间', key: 'started_at', width: 150, render: (row) => formatDate(row.started_at) || '—' },
  {
    title: '仓库',
    key: 'repository_id',
    width: 150,
    render: (row) => repos.value.find((repo) => repo.id === row.repository_id)?.name ?? `#${row.repository_id}`,
  },
  { title: '状态', key: 'status', width: 90, render: (row) => statusTag(row.status) },
  {
    title: 'commit',
    key: 'commit_sha',
    width: 110,
    render: (row) => (row.commit_sha ? h('code', { class: 'text-xs' }, row.commit_sha.slice(0, 8)) : '—'),
  },
  { title: '耗时', key: 'duration', width: 100, render: (row) => historyDuration(row) },
]

function historyDuration(row: SyncHistory): string {
  if (!row.finished_at) return '—'
  const started = new Date(row.started_at).getTime()
  const finished = new Date(row.finished_at).getTime()
  if (Number.isNaN(started) || Number.isNaN(finished)) return '—'
  return formatDuration((finished - started) / 1000)
}

function typeLabel(type: string): string {
  const labels: Record<string, string> = {
    added: '新增',
    modified: '修改',
    removed: '删除',
    answer_changed: '答案变更',
    explanation_changed: '解析变更',
    image_changed: '图片变更',
    dir_moved: '目录迁移',
    unchanged: '无变化',
  }
  return labels[type] ?? type
}

function changeTag(type: string) {
  const colors: Record<string, 'success' | 'error' | 'info' | 'warning' | 'default'> = {
    added: 'success',
    modified: 'warning',
    removed: 'error',
    answer_changed: 'info',
    explanation_changed: 'info',
    image_changed: 'info',
    dir_moved: 'warning',
    unchanged: 'default',
  }
  return h(NTag, { size: 'small', type: colors[type] ?? 'default', bordered: false }, { default: () => typeLabel(type) })
}

const fileRows = computed<DiffFileRow[]>(() => {
  const files = diff.value?.files
  if (!Array.isArray(files)) return []
  return (files as SyncDiffFile[]).map((file) => ({
    path: file.path || '—',
    change_type: file.change_type ?? '—',
    file_hash: file.file_hash ?? file.new_hash ?? file.old_hash ?? '—',
  }))
})

const fileColumns: DataTableColumns<DiffFileRow> = [
  { title: '文件路径', key: 'path', minWidth: 260, ellipsis: { tooltip: true } },
  { title: '变更', key: 'change_type', width: 130, render: (row) => changeTag(row.change_type) },
  {
    title: '文件 hash',
    key: 'file_hash',
    minWidth: 180,
    ellipsis: { tooltip: true },
    render: (row) => h('code', { class: 'text-xs' }, row.file_hash),
  },
]

function fieldFlag(fields: string[], field: string): string {
  return fields.includes(field) ? '是' : '否'
}

const diffRows = computed<DiffRow[]>(() => {
  const questions = diff.value?.questions
  if (!Array.isArray(questions)) return []
  return (questions as SyncDiffItem[]).map((item) => {
    const fields = Array.isArray(item.fields) ? item.fields : []
    return {
      qid: item.qid || '—',
      change_type: item.change_type ?? '—',
      fields: fields.length > 0 ? fields.join(', ') : '—',
      from_path: item.from_path || '—',
      to_path: item.to_path || '—',
      added: fieldFlag(fields, 'added'),
      modified: fieldFlag(fields, 'modified'),
      answer: fieldFlag(fields, 'answer') !== '否' ? '是' : item.answer ? '是' : '否',
      explanation: fieldFlag(fields, 'explanation') !== '否' ? '是' : item.explanation ? '是' : '否',
      image: fieldFlag(fields, 'image') !== '否' ? '是' : item.image || item.images ? '是' : '否',
      dir_moved: fieldFlag(fields, 'dir_moved') !== '否' ? '是' : item.dir_moved ? '是' : '否',
    }
  })
})

const questionColumns: DataTableColumns<DiffRow> = [
  { title: 'qid', key: 'qid', width: 150, ellipsis: { tooltip: true } },
  { title: '变更', key: 'change_type', width: 130, render: (row) => changeTag(row.change_type) },
  { title: '字段', key: 'fields', minWidth: 180, ellipsis: { tooltip: true } },
  { title: 'added', key: 'added', width: 80 },
  { title: 'modified', key: 'modified', width: 90 },
  { title: '答案', key: 'answer', width: 70 },
  { title: '解析', key: 'explanation', width: 70 },
  { title: '图片', key: 'image', width: 70 },
  { title: '目录迁移', key: 'dir_moved', width: 90 },
  { title: '原路径', key: 'from_path', minWidth: 180, ellipsis: { tooltip: true } },
  { title: '新路径', key: 'to_path', minWidth: 180, ellipsis: { tooltip: true } },
]

const countEntries = computed<{ key: string; value: string }[]>(() => {
  const counts = diff.value?.counts
  if (!counts) return []
  return Object.entries(counts).map(([key, value]) => ({ key: typeLabel(key), value: String(value ?? 0) }))
})

const changeColumns = [
  { key: 'qid', title: 'qid', width: 160 },
  { key: 'type', title: '类型', width: 120 },
  { key: 'module', title: '模块', width: 160 },
  { key: 'note', title: '说明' },
]

const changeRows = computed<Record<string, unknown>[]>(() => {
  const changes = report.value?.changes
  if (!changes) return []
  return changes.map((change) => ({
    qid: typeof change.qid === 'string' ? change.qid : String(change.qid ?? '—'),
    type: typeof change.type === 'string' ? `${change.type}（${typeLabel(change.type)}）` : '—',
    module: typeof change.module === 'string' ? change.module : '—',
    note:
      typeof change.note === 'string'
        ? change.note
        : typeof change.reason === 'string'
          ? change.reason
          : typeof change.detail === 'string'
            ? change.detail
            : '—',
  }))
})

const checkEntries = computed<{ key: string; value: string }[]>(() => {
  const checks = report.value?.checks
  if (!checks) return []
  return Object.entries(checks).map(([key, value]) => ({
    key,
    value: typeof value === 'string' ? value : JSON.stringify(value),
  }))
})

const reportFlags = computed(() => {
  const current = report.value
  if (!current) return []
  const flags: { label: string; type: 'success' | 'error' | 'warning' | 'info' }[] = []
  if (current.applied === false) flags.push({ label: '未写库（预检）', type: 'info' })
  if (current.protected) flags.push({ label: '受保护仓库', type: 'warning' })
  if (current.blocked) flags.push({ label: '同步被阻断', type: 'error' })
  if (current.official_overwritten) flags.push({ label: '已覆盖官方数据', type: 'error' })
  return flags
})

const rawReport = computed(() => (report.value ? JSON.stringify(report.value, null, 2) : ''))

function isSyncReport(value: unknown): value is SyncReport {
  if (typeof value !== 'object' || value === null) return false
  const record = value as Record<string, unknown>
  const optionalString = (item: unknown) => item === undefined || item === null || typeof item === 'string'
  const optionalNumber = (item: unknown) => item === undefined || item === null || typeof item === 'number'
  return (
    optionalString(record.commit) &&
    optionalString(record.branch) &&
    optionalNumber(record.added) &&
    optionalNumber(record.modified) &&
    (record.errors === undefined || record.errors === null || Array.isArray(record.errors)) &&
    (record.checks === undefined || record.checks === null || typeof record.checks === 'object')
  )
}

function readCachedReport(): CachedSyncReport | null {
  try {
    const raw = localStorage.getItem(SYNC_CACHE_KEY)
    if (!raw) return null
    const parsed: unknown = JSON.parse(raw)
    if (typeof parsed !== 'object' || parsed === null) return null
    const record = parsed as Record<string, unknown>
    if (typeof record.repoId !== 'number' || !isSyncReport(record.report)) return null
    return {
      repoId: record.repoId,
      repoName: typeof record.repoName === 'string' ? record.repoName : '',
      dryRun: record.dryRun === true,
      savedAt: typeof record.savedAt === 'string' ? record.savedAt : '',
      report: record.report,
    }
  } catch {
    return null
  }
}

function startSteps() {
  stepIndex.value = 0
  stopSteps()
  stepTimer = setInterval(() => {
    stepIndex.value = Math.min(stepIndex.value + 1, SYNC_STEPS.length - 1)
  }, 1200)
}

function stopSteps() {
  if (stepTimer !== null) {
    clearInterval(stepTimer)
    stepTimer = null
  }
}

async function loadRepos() {
  reposLoading.value = true
  reposError.value = ''
  try {
    repos.value = await adminApi.repos()
    if (selectedRepoId.value === null && repos.value.length > 0) {
      selectedRepoId.value = repos.value[0].id
      const repo = repos.value[0]
      if (!baseCommit.value && repo.last_sync_commit) baseCommit.value = repo.last_sync_commit
    }
  } catch (e) {
    repos.value = []
    reposError.value = e instanceof ApiError ? e.message : '加载仓库列表失败'
  } finally {
    reposLoading.value = false
  }
}

async function loadHistory() {
  historyLoading.value = true
  historyError.value = ''
  try {
    // /admin/sync/history 返回 PageOut，统一解包（裸数组也兼容）
    history.value = (await adminApi.syncHistory()).items
  } catch (e) {
    history.value = []
    historyError.value = e instanceof ApiError ? e.message : '加载同步历史失败'
  } finally {
    historyLoading.value = false
  }
}

/** 切换仓库时清空上一次仓库的差异，避免把 A 仓库的差异显示在 B 仓库下。 */
function onRepoChange(repoId: number | null) {
  diff.value = null
  diffError.value = ''
  diffLoaded.value = false
  headCommit.value = ''
  const repo = repos.value.find((item) => item.id === repoId) ?? null
  baseCommit.value = repo?.last_sync_commit ?? ''
  if (repoId) void loadDiff()
}

async function loadDiff() {
  if (!selectedRepoId.value) {
    // 不再静默回落到第一个仓库：没有选择就明确提示空态
    diff.value = null
    diffLoaded.value = false
    diffError.value = ''
    message.warning('请先选择仓库')
    return
  }
  diffLoading.value = true
  diffError.value = ''
  diff.value = null
  diffLoaded.value = false
  try {
    // 契约：GET /admin/sync/diff?repo_id=&base_commit=&head_commit=（参数名是 repo_id）
    const params: adminApi.SyncDiffParams = { repo_id: selectedRepoId.value }
    if (baseCommit.value.trim()) params.base_commit = baseCommit.value.trim()
    if (headCommit.value.trim()) params.head_commit = headCommit.value.trim()
    const result = await adminApi.syncDiff(params)
    diff.value = result ?? null
    diffLoaded.value = true
    if (!baseCommit.value && result?.base_commit) baseCommit.value = result.base_commit
    if (!headCommit.value && result?.head_commit) headCommit.value = result.head_commit
  } catch (e) {
    // 失败必须可见：错误态 + 重试按钮，不再伪装成"暂无数据"
    diff.value = null
    diffLoaded.value = true
    diffError.value = e instanceof ApiError ? e.message : '加载同步差异失败'
  } finally {
    diffLoading.value = false
  }
}

/** POST /admin/sync/apply：按当前 repo_id + 两个 commit 应用差异（写库 + 生成发布批次）。 */
async function applyDiff() {
  const repo = selectedRepo.value
  if (!repo) {
    message.warning('请先选择仓库')
    return
  }
  applying.value = true
  applyError.value = ''
  try {
    const payload: adminApi.SyncApplyPayload = { repo_id: repo.id }
    if (baseCommit.value.trim()) payload.base_commit = baseCommit.value.trim()
    if (headCommit.value.trim()) payload.head_commit = headCommit.value.trim()
    const result = await adminApi.syncApply(payload)
    const stats = (result?.stats ?? {}) as Record<string, unknown>
    message.success(
      `差异已应用：新增 ${stats.added ?? 0} / 修改 ${stats.modified ?? 0} / 删除 ${stats.deleted ?? 0}` +
        (result?.batch_id ? `，发布批次 #${result.batch_id}` : ''),
    )
    showApply.value = false
    await Promise.all([loadDiff(), loadHistory(), loadRepos()])
  } catch (e) {
    applyError.value = e instanceof ApiError ? e.message : '应用差异失败'
    message.error(applyError.value)
  } finally {
    applying.value = false
  }
}

async function startSync() {
  const repo = selectedRepo.value
  if (!repo) {
    message.warning('请先选择要同步的仓库')
    return
  }
  syncing.value = true
  startSteps()
  try {
    const result = await adminApi.syncRepo(repo.id, mode.value === 'dry-run')
    report.value = result
    reportLabel.value = mode.value === 'dry-run' ? '本次预检结果' : '本次同步结果'
    message.success(mode.value === 'dry-run' ? '预检完成，未写入数据库' : '同步完成')
    await Promise.all([loadHistory(), loadRepos()])
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : '同步执行失败')
  } finally {
    syncing.value = false
    stopSteps()
  }
}

async function bootstrap() {
  await loadRepos()
  void loadHistory()
  const cached = readCachedReport()
  if (cached && repos.value.some((repo) => repo.id === cached.repoId)) {
    selectedRepoId.value = cached.repoId
    report.value = cached.report
    reportLabel.value = `上次同步结果（本地缓存 · ${formatDate(cached.savedAt)}）`
  }
}

onMounted(bootstrap)
onUnmounted(stopSteps)
</script>

<template>
  <div class="min-w-0">
    <PageHeader title="题库同步" subtitle="从上游仓库拉取题目，按 qid 增量更新并生成报告">
      <template #extra>
        <n-button size="small" secondary :loading="reposLoading" @click="bootstrap">刷新</n-button>
      </template>
    </PageHeader>

    <DataCard class="mb-4">
      <div class="p-4">
        <h2 class="text-sm font-semibold text-ink">同步流程</h2>
        <div class="mt-3 flex flex-wrap items-center gap-2 text-xs">
          <template v-for="(step, index) in SYNC_STEPS" :key="step">
            <span class="rounded-sm bg-slate-100 px-2 py-1 text-muted">{{ step.replace('…', '') }}</span>
            <span v-if="index < SYNC_STEPS.length - 1" class="text-slate-300">→</span>
          </template>
        </div>
        <n-alert type="warning" :bordered="false" size="small" class="mt-3">
          异常时保留旧版本：解析或校验失败不会覆盖已有题库数据，预检（dry_run）完全不写库。
        </n-alert>
      </div>
    </DataCard>

    <div class="grid grid-cols-1 gap-4 xl:grid-cols-5">
      <DataCard class="xl:col-span-2">
        <div class="border-b border-border px-4 py-3">
          <h2 class="text-sm font-semibold text-ink">同步设置</h2>
        </div>
        <div class="space-y-4 p-4">
          <loading-state v-if="reposLoading" message="正在加载仓库…" />
          <error-state v-else-if="reposError" :message="reposError" @retry="loadRepos" />
          <empty-state v-else-if="repos.length === 0" message="尚未注册仓库，请先到「数据源管理」添加上游仓库" />
          <template v-else>
            <div>
              <label class="mb-1 block text-xs font-medium text-muted">选择仓库</label>
              <n-select
                v-model:value="selectedRepoId"
                :options="repoOptions"
                placeholder="选择要同步的仓库"
                :disabled="syncing"
                @update:value="onRepoChange"
              />
            </div>
            <div>
              <label class="mb-1 block text-xs font-medium text-muted">同步模式</label>
              <n-radio-group v-model:value="mode" :disabled="syncing">
                <n-radio-button value="dry-run">预检</n-radio-button>
                <n-radio-button value="apply">正式同步</n-radio-button>
              </n-radio-group>
              <p class="mt-1 text-xs text-muted">
                {{ mode === 'dry-run' ? '仅比对差异，不写库。' : '写入题库并触发后续蒸馏与索引。' }}
              </p>
            </div>
            <n-button type="primary" block :loading="syncing" :disabled="!selectedRepo" @click="startSync">
              开始同步
            </n-button>

            <div v-if="syncing" class="rounded border border-border bg-slate-50 p-3">
              <n-progress type="line" :percentage="100" :processing="true" :show-indicator="false" />
              <p class="mt-2 text-xs text-ink">{{ SYNC_STEPS[stepIndex] }}</p>
              <p class="mt-1 text-[11px] text-muted">步骤为界面提示，实际以后端返回为准。</p>
            </div>
          </template>
        </div>
      </DataCard>

      <DataCard class="xl:col-span-3">
        <div class="flex flex-wrap items-center justify-between gap-2 border-b border-border px-4 py-3">
          <div class="flex flex-wrap items-center gap-2">
            <h2 class="text-sm font-semibold text-ink">同步结果</h2>
            <n-tag v-if="reportLabel" size="small" type="info" :bordered="false">{{ reportLabel }}</n-tag>
            <n-tag v-for="flag in reportFlags" :key="flag.label" size="small" :type="flag.type" :bordered="false">
              {{ flag.label }}
            </n-tag>
          </div>
        </div>
        <div class="p-4">
          <empty-state v-if="!report" message="尚未执行同步，结果将在此展示" />
          <div v-else class="space-y-4">
            <n-alert v-if="report.blocked && report.reason" type="error" :bordered="false">
              {{ report.reason }}
            </n-alert>
            <n-descriptions :column="2" bordered size="small" label-placement="left">
              <n-descriptions-item label="仓库">{{ report.repository_name || selectedRepo?.name || '—' }}</n-descriptions-item>
              <n-descriptions-item label="分支">{{ report.branch || '—' }}</n-descriptions-item>
              <n-descriptions-item label="commit">
                <code class="rounded bg-slate-100 px-1.5 py-0.5 text-xs">{{ report.commit || '—' }}</code>
              </n-descriptions-item>
              <n-descriptions-item label="新增 / 修改 / 未变 / 归档">
                {{ report.added ?? 0 }} / {{ report.modified ?? 0 }} / {{ report.unchanged ?? 0 }} / {{ report.archived ?? 0 }}
              </n-descriptions-item>
            </n-descriptions>

            <div v-if="checkEntries.length > 0">
              <h3 class="mb-2 text-xs font-semibold text-muted">一致性检查</h3>
              <div class="grid grid-cols-1 gap-2 sm:grid-cols-2">
                <div
                  v-for="item in checkEntries"
                  :key="item.key"
                  class="flex items-start justify-between gap-2 rounded border border-border px-3 py-2 text-xs"
                >
                  <span class="text-muted">{{ item.key }}</span>
                  <span class="break-all text-right text-ink">{{ item.value }}</span>
                </div>
              </div>
            </div>

            <div v-if="report.errors && report.errors.length > 0">
              <h3 class="mb-2 text-xs font-semibold text-error">错误（{{ report.errors.length }}）</h3>
              <ul class="space-y-1 rounded border border-error/30 bg-red-50 p-3 text-xs text-error">
                <li v-for="(item, index) in report.errors" :key="index" class="break-all">{{ item }}</li>
              </ul>
            </div>
            <p v-else class="text-xs text-success">本次未返回错误，旧版本数据保持可用。</p>

            <div>
              <h3 class="mb-2 text-xs font-semibold text-muted">变更明细（{{ changeRows.length }}）</h3>
              <DataTable :columns="changeColumns" :rows="changeRows" row-key="qid" />
            </div>

            <details class="rounded border border-border">
              <summary class="cursor-pointer px-3 py-2 text-xs font-medium text-muted">原始响应（全部字段）</summary>
              <pre class="max-h-72 overflow-auto border-t border-border bg-slate-50 p-3 text-[11px] text-ink">{{ rawReport }}</pre>
            </details>
          </div>
        </div>
      </DataCard>
    </div>

    <DataCard class="mt-4">
      <div class="flex flex-wrap items-center justify-between gap-2 border-b border-border px-4 py-3">
        <div class="flex flex-wrap items-center gap-2">
          <h2 class="text-sm font-semibold text-ink">同步差异（commit / 文件 hash / qid 变更）</h2>
          <n-tag size="small" type="info" :bordered="false">GET /admin/sync/diff</n-tag>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <n-button size="tiny" secondary type="primary" :disabled="!diff || applying" @click="showApply = true">
            应用差异（写库）
          </n-button>
          <n-button size="tiny" secondary :loading="diffLoading" :disabled="!selectedRepoId" @click="loadDiff">
            加载差异
          </n-button>
        </div>
      </div>
      <div class="space-y-4 p-4">
        <div class="flex flex-wrap items-end gap-3">
          <label class="flex flex-col gap-1 text-xs text-muted">
            基准 commit
            <n-input v-model:value="baseCommit" size="small" placeholder="留空则由后端推断" clearable class="w-56" />
          </label>
          <label class="flex flex-col gap-1 text-xs text-muted">
            目标 commit
            <n-input v-model:value="headCommit" size="small" placeholder="留空则由后端推断" clearable class="w-56" />
          </label>
        </div>

        <n-alert v-if="applyError" type="error" :bordered="false" closable @close="applyError = ''">
          {{ applyError }}
        </n-alert>

        <loading-state v-if="diffLoading" message="正在加载同步差异…" />
        <error-state v-else-if="diffError" :message="diffError" @retry="loadDiff" />
        <empty-state
          v-else-if="!diff"
          :message="
            !selectedRepoId
              ? '未选择仓库，请先在上方选择要同步的仓库'
              : diffLoaded
                ? '本次没有差异数据（基准与目标 commit 一致）'
                : '选择仓库并点击「加载差异」查看提交与文件变更'
          "
        />
        <template v-else>
          <n-descriptions :column="2" bordered size="small" label-placement="left">
            <n-descriptions-item label="基准 commit">
              <code class="text-xs">{{ diff.base_commit || '—' }}</code>
            </n-descriptions-item>
            <n-descriptions-item label="目标 commit">
              <code class="text-xs">{{ diff.head_commit || '—' }}</code>
            </n-descriptions-item>
          </n-descriptions>

          <div v-if="countEntries.length > 0">
            <h3 class="mb-2 text-xs font-semibold text-muted">变更统计</h3>
            <div class="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-6">
              <div
                v-for="item in countEntries"
                :key="item.key"
                class="rounded border border-border px-3 py-2 text-xs"
              >
                <span class="block text-muted">{{ item.key }}</span>
                <span class="text-base font-semibold text-ink">{{ item.value }}</span>
              </div>
            </div>
          </div>

          <div>
            <h3 class="mb-2 text-xs font-semibold text-muted">文件差异（{{ fileRows.length }}）</h3>
            <empty-state v-if="fileRows.length === 0" message="无文件级差异" />
            <n-data-table v-else :columns="fileColumns" :data="fileRows" :bordered="false" size="small" />
          </div>

          <div>
            <h3 class="mb-2 text-xs font-semibold text-muted">qid 级变更（{{ diffRows.length }}）</h3>
            <empty-state v-if="diffRows.length === 0" message="无 qid 级差异" />
            <n-data-table
              v-else
              :columns="questionColumns"
              :data="diffRows"
              :bordered="false"
              size="small"
              :scroll-x="1400"
            />
          </div>

          <details v-if="diff.summary || diff.report" class="rounded border border-border">
            <summary class="cursor-pointer px-3 py-2 text-xs font-medium text-muted">同步/更新报告摘要</summary>
            <pre class="max-h-72 overflow-auto whitespace-pre-wrap break-all border-t border-border bg-slate-50 p-3 text-[11px] text-ink">{{
              typeof diff.summary === 'string' ? diff.summary : JSON.stringify(diff.summary ?? diff.report, null, 2)
            }}</pre>
          </details>
        </template>
      </div>
    </DataCard>

    <DataCard class="mt-4">
      <div class="flex items-center justify-between border-b border-border px-4 py-3">
        <h2 class="text-sm font-semibold text-ink">最近一次同步记录</h2>
        <span class="text-xs text-muted">取最近 5 条</span>
      </div>
      <div class="p-4">
        <loading-state v-if="historyLoading" message="正在加载同步历史…" />
        <error-state v-else-if="historyError" :message="historyError" @retry="loadHistory" />
        <empty-state v-else-if="history.length === 0" message="暂无同步记录" />
        <n-data-table
          v-else
          :columns="historyColumns"
          :data="history.slice(0, 5)"
          :row-key="(row: SyncHistory) => row.id"
          :bordered="false"
          size="small"
        />
      </div>
    </DataCard>
    <ConfirmDialog
      v-model:show="showApply"
      title="确认应用差异"
      :loading="applying"
      :content="
        selectedRepo
          ? `将按仓库「${selectedRepo.name}」的差异（base=${baseCommit || '后端推断'} → head=${headCommit || '后端推断'}）写入题库，并按 qid 生成新版本与发布批次。旧版本与用户记录保留。确认继续？`
          : '请先选择仓库'
      "
      @confirm="applyDiff"
    />
  </div>
</template>
