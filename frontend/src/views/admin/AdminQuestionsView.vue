<script setup lang="ts">
import { computed, h, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NAlert, NButton, NDataTable, NSelect, NTag, useMessage, type DataTableColumns } from 'naive-ui'
import * as questionsApi from '@/api/questions'
import * as adminApi from '@/api/admin'
import { ApiError } from '@/api'
import type { Question } from '@/types/api'
import PageHeader from '@/components/common/PageHeader.vue'
import StatCard from '@/components/common/StatCard.vue'
import DataCard from '@/components/common/DataCard.vue'
import SearchBar from '@/components/common/SearchBar.vue'
import Pagination from '@/components/common/Pagination.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import LoadingState from '@/components/common/LoadingState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import { DIFFICULTIES, MODULES, difficultyLabel } from '@/utils/constants'
import { formatNumber } from '@/utils/format'

const router = useRouter()
const route = useRoute()
const message = useMessage()

/** 列表筛选/分页状态，与 URL query 一一对应。 */
interface Filters {
  query: string
  moduleFilter: string | null
  difficultyFilter: string | null
  statusFilter: string
  page: number
  pageSize: number
}

const DEFAULTS: Filters = {
  query: '',
  moduleFilter: null,
  difficultyFilter: null,
  statusFilter: 'all',
  page: 1,
  pageSize: 20,
}

/** 与 components/common/Pagination.vue 的档位保持一致。 */
const PAGE_SIZES = [20, 50, 100]

const query = ref(DEFAULTS.query)
const moduleFilter = ref<string | null>(DEFAULTS.moduleFilter)
const difficultyFilter = ref<string | null>(DEFAULTS.difficultyFilter)
const statusFilter = ref<string>(DEFAULTS.statusFilter)

const items = ref<Question[]>([])
const total = ref(0)
const page = ref(DEFAULTS.page)
const pageSize = ref(DEFAULTS.pageSize)
const loading = ref(true)
const error = ref('')

/** 把当前筛选/分页状态写入 URL query（默认值不写入，保持地址干净）。 */
function syncQuery(): void {
  const next: Record<string, string> = {}
  const keyword = query.value.trim()
  if (keyword) next.query = keyword
  if (moduleFilter.value) next.moduleFilter = moduleFilter.value
  if (difficultyFilter.value) next.difficultyFilter = difficultyFilter.value
  if (statusFilter.value !== DEFAULTS.statusFilter) next.statusFilter = statusFilter.value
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
  const rawModule = text('moduleFilter')
  const rawDifficulty = text('difficultyFilter')
  const rawStatus = text('statusFilter')
  const rawPage = Number(text('page'))
  const rawPageSize = Number(text('pageSize'))
  query.value = text('query')
  moduleFilter.value = MODULES.some((item) => item === rawModule) ? rawModule : DEFAULTS.moduleFilter
  difficultyFilter.value = DIFFICULTIES.some((item) => item === rawDifficulty)
    ? rawDifficulty
    : DEFAULTS.difficultyFilter
  statusFilter.value = statusOptions.some((item) => item.value === rawStatus) ? rawStatus : DEFAULTS.statusFilter
  page.value = Number.isFinite(rawPage) && rawPage > 0 ? Math.floor(rawPage) : DEFAULTS.page
  pageSize.value =
    Number.isFinite(rawPageSize) && PAGE_SIZES.includes(rawPageSize) ? rawPageSize : DEFAULTS.pageSize
}

const pendingCount = ref(0)
const pendingLoading = ref(true)
const pendingUnavailable = ref(false)
const enqueueingQid = ref<string | null>(null)

const moduleOptions = MODULES.map((value) => ({ label: value, value }))
const difficultyOptions = DIFFICULTIES.map((value) => ({ label: difficultyLabel(value), value }))
const statusOptions = [
  { label: '全部状态', value: 'all' },
  { label: 'active（启用）', value: 'active' },
  { label: 'archived（归档）', value: 'archived' },
]

const hasClientFilter = computed(() => difficultyFilter.value !== null || statusFilter.value !== 'all')

/** 后端不支持 difficulty / status 筛选，这两个条件只在当前页内过滤。 */
const visibleItems = computed(() =>
  items.value.filter((item) => {
    if (difficultyFilter.value && item.difficulty !== difficultyFilter.value) return false
    if (statusFilter.value !== 'all' && (item.status ?? '') !== statusFilter.value) return false
    return true
  }),
)

const hitTotal = computed(() => (hasClientFilter.value ? visibleItems.value.length : total.value))

function difficultyTone(value: string | null | undefined): 'success' | 'warning' | 'error' | 'default' {
  switch (value) {
    case 'easy':
      return 'success'
    case 'medium':
      return 'warning'
    case 'hard':
      return 'error'
    default:
      return 'default'
  }
}

function statusTone(value: string | undefined): 'success' | 'default' | 'warning' {
  if (value === 'active') return 'success'
  if (value === 'archived') return 'default'
  return 'warning'
}

function truncate(text: string, max: number): string {
  const value = text.trim()
  return value.length > max ? `${value.slice(0, max)}…` : value
}

const columns: DataTableColumns<Question> = [
  { title: 'qid', key: 'qid', width: 160, ellipsis: { tooltip: true } },
  {
    title: '题干',
    key: 'stem',
    minWidth: 300,
    render: (row) => truncate(row.stem ?? '', 60),
  },
  {
    title: '模块',
    key: 'module',
    width: 130,
    render: (row) => row.module || '—',
  },
  {
    title: '二级',
    key: 'second_level',
    width: 130,
    ellipsis: { tooltip: true },
    render: (row) => row.second_level || '—',
  },
  {
    title: '难度',
    key: 'difficulty',
    width: 90,
    render: (row) =>
      h(
        NTag,
        { size: 'small', bordered: false, type: difficultyTone(row.difficulty) },
        { default: () => difficultyLabel(row.difficulty) },
      ),
  },
  {
    title: '状态',
    key: 'status',
    width: 90,
    render: (row) =>
      row.status
        ? h(NTag, { size: 'small', bordered: false, type: statusTone(row.status) }, { default: () => row.status })
        : '—',
  },
  {
    title: '操作',
    key: 'actions',
    width: 190,
    render: (row) =>
      h('div', { class: 'flex items-center gap-1' }, [
        h(
          NButton,
          {
            size: 'tiny',
            type: 'primary',
            secondary: true,
            loading: enqueueingQid.value === row.qid,
            disabled: enqueueingQid.value !== null && enqueueingQid.value !== row.qid,
            onClick: () => void enqueue(row),
          },
          { default: () => '入蒸馏队列' },
        ),
        h(
          NButton,
          { size: 'tiny', quaternary: true, onClick: () => void openDetail(row) },
          { default: () => '查看' },
        ),
      ]),
  },
]

async function loadQuestions() {
  loading.value = true
  error.value = ''
  try {
    const params: questionsApi.QuestionListParams = {
      limit: pageSize.value,
      offset: (page.value - 1) * pageSize.value,
    }
    const keyword = query.value.trim()
    if (keyword) params.q = keyword
    if (moduleFilter.value) params.module = moduleFilter.value
    const result = await questionsApi.list(params)
    items.value = result.items
    total.value = result.total
  } catch (e) {
    items.value = []
    total.value = 0
    error.value = e instanceof ApiError ? e.message : '加载题目列表失败'
  } finally {
    loading.value = false
  }
}

async function loadPending() {
  pendingLoading.value = true
  pendingUnavailable.value = false
  try {
    const tasks = await adminApi.distillTasks('pending')
    pendingCount.value = tasks.length
  } catch {
    pendingCount.value = 0
    pendingUnavailable.value = true
  } finally {
    pendingLoading.value = false
  }
}

function onSearch(value: string) {
  query.value = value
  page.value = 1
  void loadQuestions()
}

function onPageSize(size: number) {
  pageSize.value = size
  if (page.value === 1) void loadQuestions()
  else page.value = 1
}

async function enqueue(row: Question) {
  if (enqueueingQid.value !== null) return
  enqueueingQid.value = row.qid
  try {
    await adminApi.distillEnqueue({ qid: row.qid })
    message.success(`已加入蒸馏队列：${row.qid}`)
    await Promise.all([loadQuestions(), loadPending()])
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : '入队失败')
  } finally {
    enqueueingQid.value = null
  }
}

async function openDetail(row: Question) {
  await router.push({ name: 'question-detail', params: { qid: row.qid } })
}

// 必须在 watch 注册之前完成恢复，否则 watch 会把恢复出来的页码重置回 1。
readQuery()

watch(moduleFilter, () => {
  page.value = 1
  void loadQuestions()
})

watch(page, () => {
  void loadQuestions()
})

watch(
  () => [
    query.value,
    moduleFilter.value,
    difficultyFilter.value,
    statusFilter.value,
    page.value,
    pageSize.value,
  ],
  () => {
    syncQuery()
  },
)

onMounted(() => {
  void loadQuestions()
  void loadPending()
  // 规范化地址：非法参数会被清掉，默认值不会写回。
  syncQuery()
})
</script>

<template>
  <div class="min-w-0">
    <PageHeader title="题库管理" subtitle="同步题目总览、筛选审核与蒸馏入队">
      <template #extra>
        <n-button size="small" secondary :loading="loading || pendingLoading" @click="loadQuestions(); loadPending()">
          刷新
        </n-button>
      </template>
    </PageHeader>

    <n-alert type="info" :bordered="false" class="mb-4">
      题库由 GitHub 仓库同步维护，人工只做审核与蒸馏入队
    </n-alert>

    <div class="grid grid-cols-1 gap-3 sm:grid-cols-3">
      <StatCard
        label="当前筛选命中总数"
        :value="formatNumber(hitTotal)"
        :hint="hasClientFilter ? '仅当前页内统计（后端未提供难度/状态筛选）' : '后端 total 统计'"
        tone="primary"
      />
      <StatCard
        label="本页题数"
        :value="formatNumber(visibleItems.length)"
        :hint="`后端返回 ${formatNumber(items.length)} 条`"
        tone="success"
      />
      <StatCard
        label="待蒸馏数"
        :value="formatNumber(pendingCount)"
        :hint="pendingUnavailable ? '不可用' : 'pending 队列任务数'"
        :tone="pendingUnavailable ? 'error' : 'warning'"
      />
    </div>

    <DataCard class="mt-4">
      <div class="flex flex-wrap items-center gap-2 border-b border-border p-4">
        <SearchBar v-model="query" placeholder="搜索题干 / qid…" :loading="loading" @search="onSearch" />
        <n-select
          v-model:value="moduleFilter"
          :options="moduleOptions"
          placeholder="全部模块"
          clearable
          size="small"
          class="!w-44"
        />
        <n-select
          v-model:value="difficultyFilter"
          :options="difficultyOptions"
          placeholder="全部难度"
          clearable
          size="small"
          class="!w-32"
        />
        <n-select v-model:value="statusFilter" :options="statusOptions" size="small" class="!w-40" />
        <span v-if="hasClientFilter" class="ml-auto text-xs text-muted">
          难度/状态为前端过滤，仅作用于当前页
        </span>
      </div>

      <div class="p-4">
        <loading-state v-if="loading" message="正在加载题目…" />
        <error-state v-else-if="error" :message="error" @retry="loadQuestions" />
        <template v-else-if="visibleItems.length > 0">
          <n-data-table
            :columns="columns"
            :data="visibleItems"
            :row-key="(row: Question) => row.qid"
            :bordered="false"
            size="small"
          />
        </template>
        <empty-state
          v-else
          :message="items.length > 0 ? '当前筛选条件下暂无题目' : '暂无题目，请先在「题库同步」中同步仓库数据'"
        />
      </div>

      <Pagination
        v-if="!loading && !error && total > 0"
        :page="page"
        :page-size="pageSize"
        :total="total"
        @update:page="page = $event"
        @update:page-size="onPageSize"
      />
    </DataCard>
  </div>
</template>
