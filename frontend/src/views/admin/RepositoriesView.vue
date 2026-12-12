<script setup lang="ts">
import { computed, h, onMounted, reactive, ref } from 'vue'
import {
  NAlert,
  NButton,
  NDataTable,
  NDescriptions,
  NDescriptionsItem,
  NForm,
  NFormItem,
  NInput,
  NInputNumber,
  NModal,
  NSelect,
  NSwitch,
  NTag,
  useDialog,
  useMessage,
  type DataTableColumns,
  type FormInst,
  type FormRules,
} from 'naive-ui'
import * as adminApi from '@/api/admin'
import { ApiError } from '@/api'
import type {
  RepoInfo,
  SourceInfo,
  SyncHistory,
  SyncReport,
  SyncRunDueResponse,
  SyncScheduleEntry,
} from '@/types/api'
import PageHeader from '@/components/common/PageHeader.vue'
import DataCard from '@/components/common/DataCard.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import LoadingState from '@/components/common/LoadingState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import { formatDate } from '@/utils/format'

const SYNC_CACHE_KEY = 'xingce:last-sync-report'

interface RegisterForm {
  name: string
  url: string
  branch: string
  role: string
  parent_repository_id: number | null
  upstream_full_name: string
  auto_sync_enabled: boolean
  sync_interval_minutes: number
}

interface CachedSyncReport {
  repoId: number
  repoName: string
  dryRun: boolean
  savedAt: string
  report: SyncReport
}

const message = useMessage()
const dialog = useDialog()

const repos = ref<RepoInfo[]>([])
const sources = ref<SourceInfo[]>([])
/** 是否把已归档仓库也列出来（GET /admin/repos?include_archived=true）。 */
const includeArchived = ref(false)
const lifecycleBusy = ref<number | null>(null)
const loading = ref(true)
const error = ref('')
const sourceLoading = ref(false)
const sourceError = ref('')
const history = ref<SyncHistory[]>([])
const historyLoading = ref(false)
const historyError = ref('')

/** 按仓库的定时同步状态（GET /admin/sync/schedule）。 */
const schedule = ref<SyncScheduleEntry[]>([])
const scheduleLoading = ref(false)
const scheduleError = ref('')
const runningDue = ref(false)
const dueResult = ref<SyncRunDueResponse | null>(null)

const showEdit = ref(false)
const editTarget = ref<RepoInfo | null>(null)
const editSaving = ref(false)
const editError = ref('')
const editForm = reactive({
  branch: '',
  role: '',
  parent_repository_id: null as number | null,
  upstream_full_name: '',
  auto_sync_enabled: false,
  sync_interval_minutes: 1440,
})

const showRegister = ref(false)
const submitting = ref(false)
const formError = ref('')
const formRef = ref<FormInst | null>(null)
const form = reactive<RegisterForm>({
  name: '',
  url: '',
  branch: 'main',
  role: 'official',
  parent_repository_id: null,
  upstream_full_name: '',
  auto_sync_enabled: false,
  sync_interval_minutes: 1440,
})

const showSyncChoice = ref(false)
const syncTarget = ref<RepoInfo | SourceInfo | null>(null)
const syncTargetKind = ref<'repo' | 'source'>('repo')
const syncing = ref(false)
const report = ref<SyncReport | null>(null)
const reportMode = ref<'dry-run' | 'apply'>('dry-run')

const roleOptions = [
  { label: '官方（official，main 分支受保护）', value: 'official' },
  { label: '派生 fork（可同步 main 分支）', value: 'fork' },
  { label: '暂存（staging）', value: 'staging' },
  { label: '远程（remote）', value: 'remote' },
]

/**
 * 定时同步以仓库为单位配置（PATCH /admin/repos/{id} 的 auto_sync_enabled /
 * sync_interval_minutes）。真正的触发来自部署层 `deploy/scheduler.py`（或
 * 进程内 `XINGCE_AUTO_SYNC_ENABLED=1` 时的后台循环），二者都调用
 * `POST /admin/sync/run-due`；页面上的「立即执行到期同步」走同一个端点，
 * 所以不会出现"前端开关和后端实际状态不一致"的假状态。
 */
const dueCount = computed(() => schedule.value.filter((entry) => entry.is_due).length)

const scheduleColumns = computed<DataTableColumns<SyncScheduleEntry>>(() => [
  { title: '仓库', key: 'full_name', minWidth: 170, ellipsis: { tooltip: true } },
  { title: '分支', key: 'branch', width: 100, render: (row) => row.branch || '—' },
  {
    title: '开关',
    key: 'auto_sync_enabled',
    width: 90,
    render: (row) =>
      h(
        NTag,
        { size: 'small', type: row.auto_sync_enabled ? 'success' : 'default', bordered: false },
        { default: () => (row.auto_sync_enabled ? '已开启' : '已关闭') },
      ),
  },
  { title: '间隔（分钟）', key: 'sync_interval_minutes', width: 110 },
  { title: '上次自动同步', key: 'last_auto_sync_at', width: 150, render: (row) => formatDate(row.last_auto_sync_at) || '—' },
  { title: '下次到期', key: 'next_due_at', width: 150, render: (row) => formatDate(row.next_due_at) || '—' },
  {
    title: '状态',
    key: 'is_due',
    width: 90,
    render: (row) =>
      h(
        NTag,
        { size: 'small', type: row.is_due ? 'warning' : 'default', bordered: false },
        { default: () => (row.is_due ? '已到期' : '未到期') },
      ),
  },
])

const parentOptions = computed(() =>
  repos.value
    .filter((row) => row.id !== editTarget.value?.id)
    .map((row) => ({ label: `${row.name}（#${row.id}）`, value: row.id })),
)

const rules: FormRules = {
  url: [
    { required: true, message: '请输入仓库地址', trigger: ['blur', 'input'] },
    {
      trigger: ['blur', 'input'],
      validator: (_rule, value: string) => {
        if (!value) return true
        return /^https?:\/\/\S+$/i.test(value) ? true : new Error('请输入以 http:// 或 https:// 开头的合法地址')
      },
    },
  ],
}

function roleTag(role: string | null | undefined) {
  const label =
    role === 'official'
      ? '官方'
      : role === 'fork'
        ? '派生'
        : role === 'staging'
          ? '暂存'
          : role || '未设置'
  const type =
    role === 'official' ? 'success' : role === 'fork' ? 'info' : role === 'staging' ? 'warning' : 'default'
  return h(NTag, { size: 'small', type, bordered: false }, { default: () => label })
}

const columns = computed<DataTableColumns<RepoInfo>>(() => [
  { title: '名称', key: 'name', width: 150, ellipsis: { tooltip: true } },
  { title: 'full_name', key: 'full_name', width: 200, ellipsis: { tooltip: true } },
  {
    title: 'URL',
    key: 'url',
    width: 230,
    render: (row) =>
      h(
        'a',
        {
          href: row.url,
          target: '_blank',
          rel: 'noopener noreferrer',
          class: 'break-all text-brand hover:underline',
        },
        row.url,
      ),
  },
  { title: '分支', key: 'branch', width: 90 },
  {
    title: '上游 / Fork',
    key: 'lineage',
    width: 170,
    ellipsis: { tooltip: true },
    render: (row) =>
      row.upstream_full_name
        ? row.upstream_full_name
        : row.parent_repository_id
          ? `#${row.parent_repository_id}`
          : '—',
  },
  { title: '角色', key: 'role', width: 90, render: (row) => roleTag(row.role) },
  {
    title: '定时同步',
    key: 'auto_sync',
    width: 140,
    render: (row) =>
      row.auto_sync_enabled
        ? h(
            NTag,
            { size: 'small', type: 'success', bordered: false },
            { default: () => `每 ${row.sync_interval_minutes ?? 1440} 分钟` },
          )
        : h(NTag, { size: 'small', type: 'default', bordered: false }, { default: () => '关闭' }),
  },
  {
    title: '最后同步 commit',
    key: 'last_sync_commit',
    width: 130,
    render: (row) =>
      row.last_sync_commit
        ? h('code', { class: 'rounded bg-slate-100 px-1.5 py-0.5 text-xs text-ink' }, row.last_sync_commit.slice(0, 8))
        : '—',
  },
  {
    title: '最后同步时间',
    key: 'last_sync_at',
    width: 150,
    render: (row) => formatDate(row.last_sync_at) || '—',
  },
  {
    title: '操作',
    key: 'actions',
    width: 220,
    render: (row) =>
      h(
        'div',
        { class: 'flex flex-wrap gap-1' },
        row.is_archived
          ? [
              h(
                NButton,
                { size: 'small', secondary: true, type: 'primary', onClick: () => restoreRow(row) },
                { default: () => '恢复' },
              ),
            ]
          : [
              h(
                NButton,
                { size: 'small', secondary: true, type: 'primary', onClick: () => openSync(row, 'repo') },
                { default: () => '立即同步' },
              ),
              h(
                NButton,
                { size: 'small', secondary: true, onClick: () => openEdit(row) },
                { default: () => '设置' },
              ),
              h(
                NButton,
                { size: 'small', secondary: true, type: 'error', onClick: () => confirmDelete(row) },
                { default: () => '删除' },
              ),
            ],
      ),
  },
])

function sourceName(source: SourceInfo): string {
  return source.name || source.full_name || `数据源 #${source.id}`
}

function shortCommit(commit: unknown): string {
  return typeof commit === 'string' && commit ? commit.slice(0, 8) : '—'
}

const sourceColumns = computed<DataTableColumns<SourceInfo>>(() => [
  { title: 'ID', key: 'id', width: 70 },
  { title: '名称', key: 'name', width: 160, ellipsis: { tooltip: true }, render: (row) => sourceName(row) },
  {
    title: '地址',
    key: 'repo_url',
    minWidth: 200,
    ellipsis: { tooltip: true },
    render: (row) => row.url || row.repo_url || row.full_name || '—',
  },
  { title: '角色', key: 'role', width: 100, render: (row) => roleTag(row.role ?? (row.is_fork ? 'fork' : undefined)) },
  {
    title: '上游 / Fork',
    key: 'upstream',
    width: 150,
    ellipsis: { tooltip: true },
    render: (row) => row.upstream || row.fork_of || '—',
  },
  { title: '分支', key: 'branch', width: 100, render: (row) => row.branch || '—' },
  {
    title: '基准 Commit',
    key: 'base_commit',
    width: 130,
    render: (row) => h('code', { class: 'text-xs' }, shortCommit(row.base_commit)),
  },
  {
    title: '定时同步',
    key: 'auto_sync',
    width: 210,
    render: () =>
      h(
        NTag,
        { size: 'small', type: 'default', bordered: false },
        { default: () => '由部署层 scheduler 控制' },
      ),
  },
  {
    title: '操作',
    key: 'source_actions',
    width: 150,
    render: (row) =>
      h('div', { class: 'flex flex-wrap gap-1' }, [
        h(
          NButton,
          { size: 'tiny', secondary: true, type: 'primary', onClick: () => openSync(row, 'source') },
          { default: () => '预检' },
        ),
        h(
          NButton,
          { size: 'tiny', secondary: true, type: 'warning', onClick: () => openSync(row, 'source') },
          { default: () => '同步' },
        ),
      ]),
  },
])

const historyColumns = computed<DataTableColumns<SyncHistory>>(() => [
  { title: '时间', key: 'started_at', width: 150, render: (row) => formatDate(row.started_at) || '—' },
  { title: '仓库', key: 'repository_id', width: 150, render: (row) => repos.value.find((r) => r.id === row.repository_id)?.name ?? `#${row.repository_id}` },
  { title: '状态', key: 'status', width: 90, render: (row) => roleTag(row.status) },
  {
    title: 'commit',
    key: 'commit_sha',
    width: 110,
    render: (row) => h('code', { class: 'text-xs' }, shortCommit(row.commit_sha)),
  },
  { title: '错误', key: 'error', ellipsis: { tooltip: true }, render: (row) => row.error || '—' },
])

const reportFlags = computed(() => {
  const r = report.value
  if (!r) return []
  const flags: { label: string; type: 'success' | 'error' | 'warning' | 'info' }[] = []
  if (r.protected) flags.push({ label: '受保护仓库', type: 'warning' })
  if (r.blocked) flags.push({ label: '同步被阻断', type: 'error' })
  if (r.official_overwritten) flags.push({ label: '已覆盖官方数据', type: 'error' })
  if (r.applied === false) flags.push({ label: '未写库（预检）', type: 'info' })
  return flags
})

const checkEntries = computed<{ key: string; value: string }[]>(() => {
  const checks = report.value?.checks
  if (!checks) return []
  return Object.entries(checks).map(([key, value]) => ({
    key,
    value: typeof value === 'string' ? value : JSON.stringify(value),
  }))
})

async function loadRepos() {
  loading.value = true
  error.value = ''
  try {
    repos.value = await adminApi.repos(includeArchived.value)
  } catch (e) {
    repos.value = []
    error.value = e instanceof ApiError ? e.message : '加载仓库列表失败'
  } finally {
    loading.value = false
  }
}

/**
 * 删除仓库：默认归档（保留同步历史与来源文件），也可以选择彻底删除。
 * 彻底删除只有在该仓库没有同步历史/来源文件时才会成功，否则后端返回 409
 * 并提示改用归档——不会静默丢数据。
 */
function confirmDelete(row: RepoInfo) {
  dialog.warning({
    title: '删除仓库',
    content:
      `「${row.full_name || row.name}」将不再出现在列表中，定时同步会关闭。默认归档：同步历史与来源文件全部保留，可随时恢复。`,
    positiveText: '归档（推荐）',
    negativeText: '取消',
    onPositiveClick: () => archiveRow(row),
  })
}

async function archiveRow(row: RepoInfo) {
  lifecycleBusy.value = row.id
  try {
    const result = await adminApi.deleteRepo(row.id)
    message.success(result.message || '已归档')
    await Promise.all([loadRepos(), loadSchedule()])
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : '归档仓库失败')
  } finally {
    lifecycleBusy.value = null
  }
}

async function restoreRow(row: RepoInfo) {
  lifecycleBusy.value = row.id
  try {
    const result = await adminApi.restoreRepo(row.id)
    message.success(result.message || '已恢复')
    await Promise.all([loadRepos(), loadSchedule()])
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : '恢复仓库失败')
  } finally {
    lifecycleBusy.value = null
  }
}

/** 在编辑弹窗里彻底删除（仅当仓库没有子记录时可用，409 会显示后端原因）。 */
async function hardDeleteRow(row: RepoInfo) {
  dialog.error({
    title: '彻底删除仓库',
    content: `确定要彻底删除「${row.full_name || row.name}」吗？此操作不可恢复；只有没有同步历史和来源文件的仓库才能彻底删除。`,
    positiveText: '彻底删除',
    negativeText: '取消',
    onPositiveClick: async () => {
      lifecycleBusy.value = row.id
      try {
        const result = await adminApi.deleteRepo(row.id, true)
        message.success(result.message || '已彻底删除')
        await Promise.all([loadRepos(), loadSchedule()])
      } catch (e) {
        message.error(e instanceof ApiError ? e.message : '彻底删除失败')
      } finally {
        lifecycleBusy.value = null
      }
    },
  })
}

async function loadSources() {
  sourceLoading.value = true
  sourceError.value = ''
  try {
    sources.value = await adminApi.listSources()
  } catch {
    // Keep the section empty when the source list cannot be loaded
    sources.value = []
  } finally {
    sourceLoading.value = false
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

async function loadSchedule() {
  scheduleLoading.value = true
  scheduleError.value = ''
  try {
    schedule.value = await adminApi.syncSchedule()
  } catch (e) {
    schedule.value = []
    scheduleError.value = e instanceof ApiError ? e.message : '加载定时同步状态失败'
  } finally {
    scheduleLoading.value = false
  }
}

async function runDue() {
  runningDue.value = true
  try {
    dueResult.value = await adminApi.runDueSync()
    const result = dueResult.value
    if (result.failed > 0) {
      message.warning(`执行完成：成功 ${result.synced}，失败 ${result.failed}`)
    } else if (result.checked === 0) {
      message.info('当前没有到期的仓库')
    } else {
      message.success(`执行完成：成功同步 ${result.synced} 个仓库`)
    }
    await Promise.all([loadRepos(), loadSchedule(), loadHistory()])
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : '执行定时同步失败')
  } finally {
    runningDue.value = false
  }
}

function openEdit(row: RepoInfo) {
  editTarget.value = row
  editForm.branch = row.branch ?? 'main'
  editForm.role = row.role ?? ''
  editForm.parent_repository_id = row.parent_repository_id ?? null
  editForm.upstream_full_name = row.upstream_full_name ?? ''
  editForm.auto_sync_enabled = row.auto_sync_enabled ?? false
  editForm.sync_interval_minutes = row.sync_interval_minutes ?? 1440
  editError.value = ''
  showEdit.value = true
}

async function submitEdit() {
  const target = editTarget.value
  if (!target) return
  editSaving.value = true
  editError.value = ''
  try {
    await adminApi.updateRepo(target.id, {
      branch: editForm.branch.trim() || 'main',
      role: editForm.role || undefined,
      parent_repository_id: editForm.parent_repository_id,
      upstream_full_name: editForm.upstream_full_name.trim() || null,
      auto_sync_enabled: editForm.auto_sync_enabled,
      sync_interval_minutes: Math.max(1, Math.round(editForm.sync_interval_minutes || 1440)),
    })
    message.success('仓库设置已更新')
    showEdit.value = false
    await Promise.all([loadRepos(), loadSchedule()])
  } catch (e) {
    editError.value = e instanceof ApiError ? e.message : '更新仓库设置失败'
  } finally {
    editSaving.value = false
  }
}


function openRegister() {
  formError.value = ''
  showRegister.value = true
}

function resetForm() {
  form.name = ''
  form.url = ''
  form.branch = 'main'
  form.role = 'official'
  form.parent_repository_id = null
  form.upstream_full_name = ''
  form.auto_sync_enabled = false
  form.sync_interval_minutes = 1440
  formError.value = ''
}

async function submitRepo() {
  if (!formRef.value) return
  try {
    await formRef.value.validate()
  } catch {
    return
  }
  submitting.value = true
  formError.value = ''
  try {
    await adminApi.registerRepo({
      name: form.name.trim() || undefined,
      url: form.url.trim(),
      branch: form.branch.trim() || 'main',
      role: form.role,
      parent_repository_id: form.parent_repository_id,
      upstream_full_name: form.upstream_full_name.trim() || null,
      auto_sync_enabled: form.auto_sync_enabled,
      sync_interval_minutes: Math.max(1, Math.round(form.sync_interval_minutes || 1440)),
    })
    message.success('仓库注册成功')
    showRegister.value = false
    resetForm()
    await Promise.all([loadRepos(), loadSchedule()])
  } catch (e) {
    formError.value = e instanceof ApiError ? e.message : '注册仓库失败'
  } finally {
    submitting.value = false
  }
}

function openSync(target: RepoInfo | SourceInfo, kind: 'repo' | 'source' = 'repo') {
  syncTarget.value = target
  syncTargetKind.value = kind
  showSyncChoice.value = true
}

function cacheReport(repoId: number, repoName: string, payload: SyncReport, dryRun: boolean) {
  const cached: CachedSyncReport = {
    repoId,
    repoName,
    dryRun,
    savedAt: new Date().toISOString(),
    report: payload,
  }
  try {
    localStorage.setItem(SYNC_CACHE_KEY, JSON.stringify(cached))
  } catch {
    // 本地存储不可用时忽略（隐私模式 / 配额限制）
  }
}

function targetId(target: RepoInfo | SourceInfo): number {
  return target.id
}

function targetName(target: RepoInfo | SourceInfo): string {
  return 'name' in target ? target.name : sourceName(target as SourceInfo)
}

async function runSync(dryRun: boolean) {
  const target = syncTarget.value
  if (!target) return
  syncing.value = true
  try {
    const id = targetId(target)
    const result =
      syncTargetKind.value === 'source'
        ? await adminApi.syncSource(id, dryRun)
        : await adminApi.syncRepo(id, dryRun)
    report.value = result
    reportMode.value = dryRun ? 'dry-run' : 'apply'
    cacheReport(id, targetName(target), result, dryRun)
    showSyncChoice.value = false
    message.success(dryRun ? '预检完成，未写入数据库' : '同步完成')
    await Promise.all([loadRepos(), loadSources(), loadHistory()])
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : dryRun ? '预检失败' : '同步失败')
  } finally {
    syncing.value = false
  }
}

onMounted(() => {
  void loadRepos()
  void loadSources()
  void loadHistory()
  void loadSchedule()
})
</script>

<template>
  <div class="min-w-0">
    <PageHeader title="数据源管理" subtitle="管理主仓库/Fork、上游与基准 Commit，执行手动或定时同步">
      <template #extra>
        <n-button size="small" secondary :loading="loading || sourceLoading || historyLoading" @click="loadRepos(); loadSources(); loadHistory()">
          刷新
        </n-button>
        <n-button size="small" type="primary" @click="openRegister">注册仓库</n-button>
      </template>
    </PageHeader>

    <n-alert type="info" :bordered="false" class="mb-4">
      预检（dry_run）只读取仓库并比对差异，<strong>不写库</strong>；正式同步在遇到异常时会保留旧版本，
      <strong>不覆盖正式数据</strong>。
    </n-alert>

    <DataCard class="mb-4">
      <div class="flex flex-wrap items-center justify-between gap-2 border-b border-border px-4 py-3">
        <div class="flex flex-wrap items-center gap-2">
          <h2 class="text-sm font-semibold text-ink">定时同步（按仓库）</h2>
          <n-tag size="small" :type="dueCount > 0 ? 'warning' : 'default'" :bordered="false">
            {{ dueCount > 0 ? `${dueCount} 个仓库已到期` : '暂无到期' }}
          </n-tag>
        </div>
        <div class="flex items-center gap-2">
          <n-button size="tiny" secondary :loading="scheduleLoading" @click="loadSchedule">刷新</n-button>
          <n-button
            size="tiny"
            type="primary"
            :loading="runningDue"
            :disabled="dueCount === 0"
            @click="runDue"
          >
            立即执行到期同步
          </n-button>
        </div>
      </div>
      <div class="space-y-3 p-4">
        <p class="text-xs text-muted">
          每个仓库可单独开启定时同步并设置间隔（仓库列表「设置」）。自动触发由部署层
          <code class="rounded bg-slate-100 px-1 text-ink">deploy/scheduler.py</code>（或进程内
          <code class="rounded bg-slate-100 px-1 text-ink">XINGCE_AUTO_SYNC_ENABLED=1</code>）调用
          <code class="rounded bg-slate-100 px-1 text-ink">POST /admin/sync/run-due</code> 完成，
          下面的按钮走同一端点，因此状态与后端一致。
        </p>
        <n-alert v-if="dueResult" type="success" :bordered="false">
          本次检查 {{ dueResult.checked }} 个到期仓库：成功 {{ dueResult.synced }}，失败 {{ dueResult.failed }}。
          <span v-if="dueResult.results.some((item) => item.error)" class="text-error">
            失败原因：{{ dueResult.results.filter((item) => item.error).map((item) => `#${item.repository_id} ${item.error}`).join('；') }}
          </span>
        </n-alert>
        <loading-state v-if="scheduleLoading && schedule.length === 0" message="正在加载定时同步状态…" />
        <error-state v-else-if="scheduleError" :message="scheduleError" @retry="loadSchedule" />
        <empty-state v-else-if="schedule.length === 0" message="尚未注册仓库，注册后可在仓库列表开启定时同步" />
        <n-data-table
          v-else
          :columns="scheduleColumns"
          :data="schedule"
          :loading="scheduleLoading"
          :row-key="(row: SyncScheduleEntry) => row.repository_id"
          :bordered="false"
          size="small"
        />
      </div>
    </DataCard>

    <DataCard>
      <div class="flex items-center justify-between border-b border-border px-4 py-3">
        <h2 class="text-sm font-semibold text-ink">数据源（含 Fork/上游/基准 Commit）</h2>
        <span class="text-xs text-muted">共 {{ sources.length }} 个数据源</span>
      </div>
      <div class="p-4">
        <loading-state v-if="sourceLoading && sources.length === 0" message="正在加载数据源…" />
        <error-state v-else-if="sourceError" :message="sourceError" @retry="loadSources" />
        <empty-state
          v-else-if="sources.length === 0"
          message="后端暂未提供数据源列表（/admin/sources），以下仓库列表仍可使用"
        />
        <n-data-table
          v-else
          :columns="sourceColumns"
          :data="sources"
          :loading="sourceLoading"
          :row-key="(row: SourceInfo) => row.id"
          :bordered="false"
          size="small"
        />
      </div>
    </DataCard>

    <DataCard class="mt-4">
      <div class="flex items-center justify-between border-b border-border px-4 py-3">
        <h2 class="text-sm font-semibold text-ink">仓库列表</h2>
        <div class="flex items-center gap-3">
          <label class="flex items-center gap-2 text-xs text-muted">
            <n-switch v-model:value="includeArchived" size="small" @update:value="loadRepos" />
            显示已归档
          </label>
          <span class="text-xs text-muted">共 {{ repos.length }} 个仓库</span>
        </div>
      </div>
      <div class="p-4">
        <loading-state v-if="loading && repos.length === 0" message="正在加载仓库列表…" />
        <error-state v-else-if="error" :message="error" @retry="loadRepos" />
        <empty-state v-else-if="repos.length === 0" message="尚未注册仓库，请先添加上游题库仓库" />
        <n-data-table
          v-else
          :columns="columns"
          :data="repos"
          :loading="loading"
          :row-key="(row: RepoInfo) => row.id"
          :bordered="false"
          size="small"
        />
      </div>
    </DataCard>

    <DataCard v-if="report" class="mt-4">
      <div class="flex flex-wrap items-center justify-between gap-2 border-b border-border px-4 py-3">
        <div class="flex flex-wrap items-center gap-2">
          <h2 class="text-sm font-semibold text-ink">同步结果</h2>
          <n-tag size="small" :type="reportMode === 'dry-run' ? 'info' : 'success'" :bordered="false">
            {{ reportMode === 'dry-run' ? '预检（未写库）' : '正式同步' }}
          </n-tag>
          <n-tag v-for="flag in reportFlags" :key="flag.label" size="small" :type="flag.type" :bordered="false">
            {{ flag.label }}
          </n-tag>
        </div>
        <n-button size="tiny" quaternary @click="report = null">收起</n-button>
      </div>

      <div class="space-y-4 p-4">
        <n-descriptions :column="3" bordered size="small" label-placement="left">
          <n-descriptions-item label="仓库">
            {{ report.repository_name || (syncTarget ? targetName(syncTarget) : '—') }}
          </n-descriptions-item>
          <n-descriptions-item label="分支">{{ report.branch || '—' }}</n-descriptions-item>
          <n-descriptions-item label="commit">
            <code class="rounded bg-slate-100 px-1.5 py-0.5 text-xs">{{ report.commit || '—' }}</code>
          </n-descriptions-item>
          <n-descriptions-item label="新增">{{ report.added ?? 0 }}</n-descriptions-item>
          <n-descriptions-item label="修改">{{ report.modified ?? 0 }}</n-descriptions-item>
          <n-descriptions-item label="未变">{{ report.unchanged ?? 0 }}</n-descriptions-item>
          <n-descriptions-item label="归档">{{ report.archived ?? 0 }}</n-descriptions-item>
        </n-descriptions>

        <div v-if="checkEntries.length > 0">
          <h3 class="mb-2 text-xs font-semibold text-muted">一致性检查</h3>
          <div class="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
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
          <h3 class="mb-2 text-xs font-semibold text-error">错误列表（{{ report.errors.length }}）</h3>
          <ul class="space-y-1 rounded border border-error/30 bg-red-50 p-3 text-xs text-error">
            <li v-for="(item, index) in report.errors" :key="index" class="break-all">{{ item }}</li>
          </ul>
        </div>
        <p v-else class="text-xs text-success">本次同步未返回错误。</p>
      </div>
    </DataCard>

    <DataCard class="mt-4">
      <div class="flex items-center justify-between border-b border-border px-4 py-3">
        <h2 class="text-sm font-semibold text-ink">同步状态历史</h2>
        <span class="text-xs text-muted">最近 10 条</span>
      </div>
      <div class="p-4">
        <loading-state v-if="historyLoading && history.length === 0" message="正在加载同步历史…" />
        <error-state v-else-if="historyError" :message="historyError" @retry="loadHistory" />
        <empty-state v-else-if="history.length === 0" message="暂无同步记录" />
        <n-data-table
          v-else
          :columns="historyColumns"
          :data="history.slice(0, 10)"
          :loading="historyLoading"
          :row-key="(row: SyncHistory) => row.id"
          :bordered="false"
          size="small"
        />
      </div>
    </DataCard>

    <n-modal v-model:show="showEdit" preset="card" title="仓库设置（分支 / 血缘 / 定时同步）" class="w-[min(560px,92vw)]">
      <n-form label-placement="top">
        <n-form-item label="仓库">
          <span class="text-sm text-ink">{{ editTarget?.name }}（#{{ editTarget?.id }}）</span>
        </n-form-item>
        <n-form-item label="分支">
          <n-input v-model:value="editForm.branch" placeholder="main" clearable />
        </n-form-item>
        <n-form-item label="角色">
          <n-select
            v-model:value="editForm.role"
            :options="roleOptions"
            placeholder="选择角色（派生 fork 才能同步 main 分支）"
          />
        </n-form-item>
        <n-form-item label="父仓库（Fork 来源）">
          <n-select
            v-model:value="editForm.parent_repository_id"
            :options="parentOptions"
            placeholder="不设置则视为独立仓库"
            clearable
            filterable
          />
        </n-form-item>
        <n-form-item label="上游名称（owner/repo）">
          <n-input v-model:value="editForm.upstream_full_name" placeholder="例如：owner/xingce-bank" clearable />
        </n-form-item>
        <n-form-item label="开启定时同步">
          <n-switch v-model:value="editForm.auto_sync_enabled" />
        </n-form-item>
        <n-form-item label="同步间隔（分钟）">
          <n-input-number
            v-model:value="editForm.sync_interval_minutes"
            :min="1"
            :step="30"
            class="w-full"
            :disabled="!editForm.auto_sync_enabled"
          />
        </n-form-item>
        <n-alert v-if="editError" type="error" :bordered="false" class="mb-3">{{ editError }}</n-alert>
        <div class="flex items-center justify-between gap-2">
          <n-button
            v-if="editTarget"
            size="small"
            secondary
            type="error"
            :loading="lifecycleBusy === editTarget.id"
            @click="hardDeleteRow(editTarget)"
          >
            彻底删除
          </n-button>
          <div class="flex justify-end gap-2">
            <n-button secondary :disabled="editSaving" @click="showEdit = false">取消</n-button>
            <n-button type="primary" :loading="editSaving" @click="submitEdit">保存</n-button>
          </div>
        </div>
      </n-form>
    </n-modal>

    <n-modal v-model:show="showRegister" preset="card" title="注册上游仓库" class="w-[min(560px,92vw)]">
      <n-form ref="formRef" :model="form" :rules="rules" label-placement="top">
        <n-form-item label="仓库名称" path="name">
          <n-input v-model:value="form.name" placeholder="例如：行测题库主仓库" clearable />
        </n-form-item>
        <n-form-item label="仓库地址" path="url" required>
          <n-input v-model:value="form.url" placeholder="https://github.com/org/repo.git" clearable />
        </n-form-item>
        <n-form-item label="分支" path="branch">
          <n-input v-model:value="form.branch" placeholder="main" clearable />
        </n-form-item>
        <n-form-item label="角色" path="role">
          <n-select v-model:value="form.role" :options="roleOptions" />
        </n-form-item>
        <n-form-item label="父仓库（Fork 来源）">
          <n-select
            v-model:value="form.parent_repository_id"
            :options="parentOptions"
            placeholder="独立仓库可不填"
            clearable
            filterable
          />
        </n-form-item>
        <n-form-item label="上游名称（owner/repo）">
          <n-input v-model:value="form.upstream_full_name" placeholder="例如：owner/xingce-bank" clearable />
        </n-form-item>
        <n-form-item label="注册后开启定时同步">
          <n-switch v-model:value="form.auto_sync_enabled" />
        </n-form-item>
        <n-form-item v-if="form.auto_sync_enabled" label="同步间隔（分钟）">
          <n-input-number v-model:value="form.sync_interval_minutes" :min="1" :step="30" class="w-full" />
        </n-form-item>
        <n-alert v-if="formError" type="error" :bordered="false" class="mb-3">{{ formError }}</n-alert>
        <div class="flex justify-end gap-2">
          <n-button secondary :disabled="submitting" @click="showRegister = false">取消</n-button>
          <n-button type="primary" :loading="submitting" @click="submitRepo">注册</n-button>
        </div>
      </n-form>
    </n-modal>

    <n-modal v-model:show="showSyncChoice" preset="card" title="选择同步方式" class="w-[min(520px,92vw)]">
      <p class="mb-3 text-sm text-muted">
        目标：<span class="font-medium text-ink">{{ syncTarget ? targetName(syncTarget) : '—' }}</span>
      </p>
      <p class="mb-4 text-xs text-muted">
        预检只读取并比对差异，不写库；正式同步会按 qid 增量写入，异常时保留旧版本。
      </p>
      <div class="flex flex-wrap justify-end gap-2">
        <n-button secondary :disabled="syncing" @click="showSyncChoice = false">取消</n-button>
        <n-button secondary type="primary" :loading="syncing" @click="runSync(true)">仅预检（dry_run）</n-button>
        <n-button type="primary" :loading="syncing" @click="runSync(false)">正式同步</n-button>
      </div>
    </n-modal>
  </div>
</template>
