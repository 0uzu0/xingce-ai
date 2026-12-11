<script setup lang="ts">
/**
 * 日志管理 —— 导入 / 同步 / 蒸馏 / 写操作的系统日志检索。
 */
import { computed, h, onMounted, ref, watch, type VNodeChild } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  NButton,
  NDataTable,
  NInput,
  NPagination,
  NSelect,
  NSkeleton,
  NTag,
  type DataTableColumns,
} from 'naive-ui'
import { ApiError } from '@/api'
import {
  ADMIN_LOG_LEVELS,
  adminLogsApi,
  type AdminLogItem,
  type AdminLogSummary,
} from '@/api/adminConfig'
import PageHeader from '@/components/common/PageHeader.vue'
import DataCard from '@/components/common/DataCard.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import StatCard from '@/components/common/StatCard.vue'
import { formatDate } from '@/utils/format'

/** 列表筛选/分页状态，与 URL query 一一对应。 */
interface Filters {
  levelFilter: string[]
  keyword: string
  page: number
  pageSize: number
}

const DEFAULTS: Filters = {
  levelFilter: [],
  keyword: '',
  page: 1,
  pageSize: 20,
}

/** 与 components/common/Pagination.vue 的档位保持一致。 */
const PAGE_SIZES = [20, 50, 100]

const router = useRouter()
const route = useRoute()

const items = ref<AdminLogItem[]>([])
const total = ref(0)
const page = ref(DEFAULTS.page)
const pageSize = ref(DEFAULTS.pageSize)
const levelFilter = ref<string[]>([...DEFAULTS.levelFilter])
const keyword = ref(DEFAULTS.keyword)
const loading = ref(false)
const error = ref('')
const summary = ref<AdminLogSummary | null>(null)

const levelOptions = ADMIN_LOG_LEVELS.map((level) => ({ label: level, value: level }))

/** 把当前筛选/分页状态写入 URL query（默认值不写入，保持地址干净）。 */
function syncQuery(): void {
  const next: Record<string, string> = {}
  if (levelFilter.value.length > 0) next.level = levelFilter.value.join(',')
  if (keyword.value.trim()) next.keyword = keyword.value.trim()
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
  const rawLevel = text('level')
  const rawPage = Number(text('page'))
  const rawPageSize = Number(text('pageSize'))
  levelFilter.value = rawLevel
    ? rawLevel
        .split(',')
        .filter((level) => ADMIN_LOG_LEVELS.some((option) => option === level))
    : [...DEFAULTS.levelFilter]
  keyword.value = text('keyword')
  page.value = Number.isFinite(rawPage) && rawPage > 0 ? Math.floor(rawPage) : DEFAULTS.page
  pageSize.value =
    Number.isFinite(rawPageSize) && PAGE_SIZES.includes(rawPageSize) ? rawPageSize : DEFAULTS.pageSize
}

// 必须在 watch 注册之前完成恢复，否则 watch 会把恢复出来的页码重置回 1。
readQuery()

const levelTagType: Record<string, 'info' | 'warning' | 'error'> = {
  INFO: 'info',
  WARNING: 'warning',
  ERROR: 'error',
}

const rowKey = (row: AdminLogItem): number => row.id

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const result = await adminLogsApi.list({
      ...(levelFilter.value.length > 0 ? { level: levelFilter.value.join(',') } : {}),
      ...(keyword.value.trim() ? { q: keyword.value.trim() } : {}),
      limit: pageSize.value,
      offset: (page.value - 1) * pageSize.value,
    })
    items.value = (result.items ?? [])
      .slice()
      .sort(
        (a: AdminLogItem, b: AdminLogItem) =>
          new Date(b.created_at).getTime() - new Date(a.created_at).getTime(),
      )
    total.value = result.total ?? 0
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '加载日志失败，请稍后重试'
    items.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

async function loadSummary(): Promise<void> {
  try {
    summary.value = await adminLogsApi.summary()
  } catch {
    // 统计信息失败不影响主列表，忽略即可
    summary.value = null
  }
}

onMounted(() => {
  void load()
  void loadSummary()
  // 规范化地址：非法参数会被清掉，默认值不会写回。
  syncQuery()
})

watch(levelFilter, () => {
  page.value = 1
  void load()
})

watch(
  () => [levelFilter.value.join(','), keyword.value, page.value, pageSize.value],
  () => {
    syncQuery()
  },
)

function onPageChange(value: number): void {
  page.value = value
  void load()
}

function onPageSizeChange(value: number): void {
  pageSize.value = value
  page.value = 1
  void load()
}

function applyKeyword(): void {
  page.value = 1
  void load()
}

function refresh(): void {
  page.value = 1
  void load()
  void loadSummary()
}

function formatContext(context: AdminLogItem['context']): string {
  if (context === undefined || context === null || context === '') return ''
  if (typeof context === 'string') return context
  try {
    return JSON.stringify(context, null, 2)
  } catch {
    return String(context)
  }
}

function renderLevel(row: AdminLogItem): VNodeChild {
  const type = levelTagType[row.level] ?? 'default'
  return h(NTag, { type, size: 'small' }, { default: () => row.level })
}

const columns = computed<DataTableColumns<AdminLogItem>>(() => [
  {
    type: 'expand',
    width: 40,
    expandable: (row: AdminLogItem) => Boolean(row.context),
    renderExpand: (row: AdminLogItem) =>
      h('div', { class: 'px-1 py-1' }, [
        h('div', { class: 'mb-1 text-xs text-muted' }, '上下文（context）'),
        h(
          'pre',
          {
            class:
              'max-h-[320px] overflow-auto whitespace-pre-wrap break-all rounded border border-border bg-slate-50 p-3 font-mono text-xs text-ink',
          },
          formatContext(row.context),
        ),
      ]),
  },
  {
    title: '时间',
    key: 'created_at',
    width: 170,
    render: (row: AdminLogItem) => formatDate(row.created_at, 'YYYY-MM-DD HH:mm:ss'),
  },
  { title: '级别', key: 'level', width: 100, render: (row: AdminLogItem) => renderLevel(row) },
  {
    title: '消息',
    key: 'message',
    ellipsis: { tooltip: true },
    render: (row: AdminLogItem) => row.message,
  },
])
</script>

<template>
  <div class="min-w-0">
    <PageHeader title="日志管理" subtitle="查看导入 / 同步 / 蒸馏 / 写操作产生的系统日志">
      <template #extra>
        <n-button :loading="loading" @click="refresh">刷新</n-button>
      </template>
    </PageHeader>

    <!-- 级别统计 -->
    <div class="mb-4 grid gap-3 sm:grid-cols-3">
      <StatCard
        label="INFO"
        :value="summary?.levels?.INFO ?? 0"
        hint="常规信息"
        tone="primary"
      />
      <StatCard
        label="WARNING"
        :value="summary?.levels?.WARNING ?? 0"
        hint="需要注意的告警"
        tone="warning"
      />
      <StatCard label="ERROR" :value="summary?.levels?.ERROR ?? 0" hint="错误与异常" tone="error" />
    </div>

    <!-- 筛选 -->
    <DataCard class="mb-4">
      <div class="flex flex-wrap items-center gap-3">
        <div class="w-[220px]">
          <n-select
            v-model:value="levelFilter"
            multiple
            clearable
            placeholder="级别（可多选）"
            :options="levelOptions"
          />
        </div>
        <div class="min-w-[240px] flex-1">
          <n-input
            v-model:value="keyword"
            clearable
            placeholder="关键词搜索消息内容"
            @keyup.enter="applyKeyword"
            @clear="applyKeyword"
          />
        </div>
        <n-button type="primary" :loading="loading" @click="applyKeyword">查询</n-button>
      </div>
    </DataCard>

    <!-- 列表 -->
    <DataCard>
      <n-skeleton v-if="loading && items.length === 0" text :repeat="6" class="px-1" />

      <ErrorState v-else-if="error" :message="error" @retry="load" />

      <div v-else-if="items.length === 0" class="py-2">
        <EmptyState message="暂无日志" />
        <p class="text-center text-xs text-muted">
          系统日志会在导入 / 同步 / 蒸馏 / 写操作时产生，稍后刷新即可看到。
        </p>
      </div>

      <template v-else>
        <n-data-table
          :columns="columns"
          :data="items"
          :row-key="rowKey"
          :bordered="false"
          size="small"
        />
        <div class="mt-3 flex justify-end">
          <n-pagination
            :page="page"
            :page-size="pageSize"
            :page-sizes="[20, 50, 100]"
            :page-slot="5"
            show-size-picker
            :item-count="total"
            @update:page="onPageChange"
            @update:page-size="onPageSizeChange"
          />
        </div>
      </template>
    </DataCard>
  </div>
</template>
