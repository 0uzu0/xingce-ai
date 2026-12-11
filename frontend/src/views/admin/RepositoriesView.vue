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
  NModal,
  NSelect,
  NTag,
  useMessage,
  type DataTableColumns,
  type FormInst,
  type FormRules,
} from 'naive-ui'
import * as adminApi from '@/api/admin'
import { ApiError } from '@/api'
import type { RepoInfo, SourceInfo, SyncHistory, SyncReport } from '@/types/api'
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
}

interface CachedSyncReport {
  repoId: number
  repoName: string
  dryRun: boolean
  savedAt: string
  report: SyncReport
}

const message = useMessage()

const repos = ref<RepoInfo[]>([])
const sources = ref<SourceInfo[]>([])
const loading = ref(true)
const error = ref('')
const sourceLoading = ref(false)
const sourceError = ref('')
const history = ref<SyncHistory[]>([])
const historyLoading = ref(false)
const historyError = ref('')

const showRegister = ref(false)
const submitting = ref(false)
const formError = ref('')
const formRef = ref<FormInst | null>(null)
const form = reactive<RegisterForm>({ name: '', url: '', branch: 'main', role: 'official' })

const showSyncChoice = ref(false)
const syncTarget = ref<RepoInfo | SourceInfo | null>(null)
const syncTargetKind = ref<'repo' | 'source'>('repo')
const syncing = ref(false)
const report = ref<SyncReport | null>(null)
const reportMode = ref<'dry-run' | 'apply'>('dry-run')

const roleOptions = [
  { label: '官方（official）', value: 'official' },
  { label: '暂存（staging）', value: 'staging' },
]

/**
 * 定时同步的真实来源是部署层 scheduler（环境变量 XINGCE_SYNC_ENABLED /
 * XINGCE_SYNC_INTERVAL_SECONDS），前端没有可写的开关：旧实现把"定时同步开关"
 * 写进 localStorage，纯属假状态，已删除。后端目前也没有 /admin/scheduler 端点，
 * 因此这里只做静态说明，不再伪造可交互的开关。
 */
const schedulerInfo = {
  enabledEnv: 'XINGCE_SYNC_ENABLED',
  intervalEnv: 'XINGCE_SYNC_INTERVAL_SECONDS',
}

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
  const label = role === 'official' ? '官方' : role === 'staging' ? '暂存' : role || '未设置'
  const type = role === 'official' ? 'success' : role === 'staging' ? 'warning' : 'default'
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
  { title: '角色', key: 'role', width: 90, render: (row) => roleTag(row.role) },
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
    width: 110,
    render: (row) =>
      h(
        NButton,
        { size: 'small', secondary: true, type: 'primary', onClick: () => openSync(row, 'repo') },
        { default: () => '立即同步' },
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
    repos.value = await adminApi.repos()
  } catch (e) {
    repos.value = []
    error.value = e instanceof ApiError ? e.message : '加载仓库列表失败'
  } finally {
    loading.value = false
  }
}

async function loadSources() {
  sourceLoading.value = true
  sourceError.value = ''
  try {
    sources.value = await adminApi.listSources()
  } catch {
    // Endpoint may not exist yet — leave the section empty instead of breaking the page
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

function openRegister() {
  formError.value = ''
  showRegister.value = true
}

function resetForm() {
  form.name = ''
  form.url = ''
  form.branch = 'main'
  form.role = 'official'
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
    })
    message.success('仓库注册成功')
    showRegister.value = false
    resetForm()
    await loadRepos()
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
        <h2 class="text-sm font-semibold text-ink">定时同步（部署层调度）</h2>
        <n-tag size="small" type="default" :bordered="false">只读</n-tag>
      </div>
      <div class="space-y-2 p-4 text-xs text-muted">
        <p>
          定时同步由部署层 scheduler 控制（环境变量
          <code class="rounded bg-slate-100 px-1 text-ink">{{ schedulerInfo.enabledEnv }}</code> 与
          <code class="rounded bg-slate-100 px-1 text-ink">{{ schedulerInfo.intervalEnv }}</code>），
          本页面无法开启或调整；后端目前也没有 <code>/admin/scheduler</code> 类端点，因此这里只做说明，
          <strong>不再保存任何 localStorage 假状态</strong>。
        </p>
        <p>需要立即同步请使用仓库列表的「立即同步」（预检 / 正式同步），结果会写入同步历史。</p>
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
        <span class="text-xs text-muted">共 {{ repos.length }} 个仓库</span>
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
