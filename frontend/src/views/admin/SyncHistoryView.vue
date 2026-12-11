<script setup lang="ts">
import { computed, h, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  NButton,
  NDataTable,
  NDatePicker,
  NModal,
  NSelect,
  NTag,
  type DataTableColumns,
} from 'naive-ui'
import * as adminApi from '@/api/admin'
import { ApiError } from '@/api'
import type { SyncHistory } from '@/types/api'
import PageHeader from '@/components/common/PageHeader.vue'
import DataCard from '@/components/common/DataCard.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import LoadingState from '@/components/common/LoadingState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import Pagination from '@/components/common/Pagination.vue'
import { formatDate, formatDuration } from '@/utils/format'

/** 列表筛选/分页状态，与 URL query 一一对应。 */
interface Filters {
  statusFilter: string
  range: [number, number] | null
  page: number
  pageSize: number
}

const DEFAULTS: Filters = {
  statusFilter: 'all',
  range: null,
  page: 1,
  pageSize: 20,
}

/** 与 components/common/Pagination.vue 的档位保持一致。 */
const PAGE_SIZES = [20, 50, 100]

const router = useRouter()
const route = useRoute()

const statusOptions = [
  { label: '全部状态', value: 'all' },
  { label: '成功', value: 'success' },
  { label: '失败', value: 'failed' },
  { label: '进行中', value: 'running' },
  { label: '已阻断', value: 'blocked' },
]

const rows = ref<SyncHistory[]>([])
const loading = ref(true)
const error = ref('')

const statusFilter = ref<string>(DEFAULTS.statusFilter)
const range = ref<number | [number, number] | null>(DEFAULTS.range)

const page = ref(DEFAULTS.page)
const pageSize = ref(DEFAULTS.pageSize)

const showSummary = ref(false)
const summaryText = ref('')
const summaryRow = ref<SyncHistory | null>(null)

/** 把当前筛选/分页状态写入 URL query（默认值不写入，保持地址干净）。 */
function syncQuery(): void {
  const next: Record<string, string> = {}
  if (statusFilter.value !== DEFAULTS.statusFilter) next.status = statusFilter.value
  const value = range.value
  if (Array.isArray(value)) {
    next.from = String(value[0])
    next.to = String(value[1])
  }
  if (page.value !== DEFAULTS.page) next.page = String(page.value)
  if (pageSize.value !== DEFAULTS.pageSize) next.pageSize = String(pageSize.value)
  const current = JSON.stringify(
    Object.fromEntries(Object.entries(route.query).map(([key, value]) => [key, String(value)])),
  )
  if (JSON.stringify(next) !== current) void router.replace({ query: next })
}

/** 从 URL query 读回筛选/分页状态，非法值回退到默认值。 */
function readQuery(): void {
  const source = route.query
  const text = (key: string): string => (typeof source[key] === 'string' ? String(source[key]) : '')
  const rawStatus = text('status')
  const rawFrom = Number(text('from'))
  const rawTo = Number(text('to'))
  const rawPage = Number(text('page'))
  const rawPageSize = Number(text('pageSize'))
  const hasRange = Number.isFinite(rawFrom) && Number.isFinite(rawTo) && rawFrom > 0 && rawTo >= rawFrom
  statusFilter.value = statusOptions.some((item) => item.value === rawStatus) ? rawStatus : DEFAULTS.statusFilter
  range.value = hasRange ? [rawFrom, rawTo] : DEFAULTS.range
  page.value = Number.isFinite(rawPage) && rawPage > 0 ? Math.floor(rawPage) : DEFAULTS.page
  pageSize.value =
    Number.isFinite(rawPageSize) && PAGE_SIZES.includes(rawPageSize) ? rawPageSize : DEFAULTS.pageSize
}

// 必须在 watch 注册之前完成恢复，否则 watch 会把恢复出来的页码重置回 1。
readQuery()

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

function durationOf(row: SyncHistory): string {
  if (!row.finished_at) return row.status === 'running' ? '进行中' : '—'
  const started = new Date(row.started_at).getTime()
  const finished = new Date(row.finished_at).getTime()
  if (Number.isNaN(started) || Number.isNaN(finished)) return '—'
  return formatDuration((finished - started) / 1000)
}

function openSummary(row: SyncHistory) {
  summaryRow.value = row
  summaryText.value = row.summary ? JSON.stringify(row.summary, null, 2) : '（该记录没有 summary 内容）'
  showSummary.value = true
}

const columns: DataTableColumns<SyncHistory> = [
  { title: '状态', key: 'status', width: 90, render: (row) => statusTag(row.status) },
  {
    title: '开始时间',
    key: 'started_at',
    width: 150,
    render: (row) => formatDate(row.started_at) || '—',
  },
  {
    title: '结束时间',
    key: 'finished_at',
    width: 150,
    render: (row) => formatDate(row.finished_at) || '—',
  },
  { title: '耗时', key: 'duration', width: 100, render: (row) => durationOf(row) },
  {
    title: 'commit',
    key: 'commit_sha',
    width: 110,
    render: (row) =>
      row.commit_sha ? h('code', { class: 'rounded bg-slate-100 px-1.5 py-0.5 text-xs' }, row.commit_sha.slice(0, 8)) : '—',
  },
  {
    title: '错误摘要',
    key: 'error',
    minWidth: 200,
    ellipsis: { tooltip: true },
    render: (row) => row.error || '—',
  },
  {
    title: '操作',
    key: 'actions',
    width: 100,
    render: (row) =>
      h(
        NButton,
        { size: 'tiny', quaternary: true, type: 'primary', onClick: () => openSummary(row) },
        { default: () => '查看 summary' },
      ),
  },
]

const filtered = computed<SyncHistory[]>(() => {
  const value = range.value
  return rows.value.filter((row) => {
    if (statusFilter.value !== 'all' && row.status !== statusFilter.value) return false
    if (!Array.isArray(value)) return true
    const started = new Date(row.started_at).getTime()
    if (Number.isNaN(started)) return false
    return started >= value[0] && started <= value[1]
  })
})

const paged = computed<SyncHistory[]>(() => filtered.value.slice((page.value - 1) * pageSize.value, page.value * pageSize.value))

watch([statusFilter, range, pageSize], () => {
  page.value = 1
})

watch(
  () => [statusFilter.value, range.value, page.value, pageSize.value],
  () => {
    syncQuery()
  },
)

async function load() {
  loading.value = true
  error.value = ''
  try {
    // /admin/sync/history 返回 PageOut，统一解包（裸数组也兼容）
    rows.value = (await adminApi.syncHistory()).items
    const maxPage = Math.max(1, Math.ceil(filtered.value.length / pageSize.value))
    if (page.value > maxPage) page.value = maxPage
  } catch (e) {
    rows.value = []
    error.value = e instanceof ApiError ? e.message : '加载更新历史失败'
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  void load()
  // 规范化地址：非法参数会被清掉，默认值不会写回。
  syncQuery()
})
</script>

<template>
  <div class="min-w-0">
    <PageHeader title="更新历史" subtitle="题库同步记录、状态与摘要明细">
      <template #extra>
        <n-button size="small" secondary :loading="loading" @click="load">刷新</n-button>
      </template>
    </PageHeader>

    <DataCard>
      <div class="flex flex-wrap items-center justify-between gap-3 border-b border-border px-4 py-3">
        <div class="flex flex-wrap items-center gap-2">
          <n-select v-model:value="statusFilter" :options="statusOptions" class="w-36" size="small" />
          <n-date-picker
            v-model:value="range"
            type="daterange"
            clearable
            size="small"
            class="w-64"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
          />
          <n-button size="small" quaternary @click="statusFilter = 'all'; range = null">重置筛选</n-button>
        </div>
        <span class="text-xs text-muted">共 {{ filtered.length }} 条记录</span>
      </div>

      <div class="p-4">
        <loading-state v-if="loading" message="正在加载同步历史…" />
        <error-state v-else-if="error" :message="error" @retry="load" />
        <empty-state v-else-if="filtered.length === 0" message="暂无同步记录" />
        <template v-else>
          <n-data-table
            :columns="columns"
            :data="paged"
            :row-key="(row: SyncHistory) => row.id"
            :bordered="false"
            size="small"
          />
          <Pagination v-model:page="page" v-model:page-size="pageSize" :total="filtered.length" />
        </template>
      </div>
    </DataCard>

    <n-modal v-model:show="showSummary" preset="card" title="同步摘要（summary）" class="w-[min(720px,94vw)]">
      <p v-if="summaryRow" class="mb-2 text-xs text-muted">
        记录 #{{ summaryRow.id }} · {{ formatDate(summaryRow.started_at) }} · {{ summaryRow.status }}
      </p>
      <pre class="max-h-[60vh] overflow-auto rounded border border-border bg-slate-50 p-3 text-xs text-ink">{{ summaryText }}</pre>
    </n-modal>
  </div>
</template>
