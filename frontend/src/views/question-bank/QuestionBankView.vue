<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NButton, NIcon, NSelect, NTag, useMessage } from 'naive-ui'
import { SearchOutline } from '@vicons/ionicons5'
import PageHeader from '@/components/common/PageHeader.vue'
import FilterPanel from '@/components/common/FilterPanel.vue'
import SearchBar from '@/components/common/SearchBar.vue'
import Pagination from '@/components/common/Pagination.vue'
import StatCard from '@/components/common/StatCard.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import LoadingState from '@/components/common/LoadingState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import * as questionsApi from '@/api/questions'
import * as practiceApi from '@/api/practice'
import type { Question } from '@/types/api'
import { ApiError } from '@/api'
import { DIFFICULTIES, MODULES, difficultyLabel } from '@/utils/constants'
import { formatNumber } from '@/utils/format'

interface Filters {
  q: string
  module: string | null
  secondLevel: string | null
  difficulty: string | null
  sort: string
  page: number
  pageSize: number
}

const DEFAULTS: Filters = {
  q: '',
  module: null,
  secondLevel: null,
  difficulty: null,
  sort: 'default',
  page: 1,
  pageSize: 20,
}

const route = useRoute()
const router = useRouter()
const message = useMessage()

const filters = reactive<Filters>({ ...DEFAULTS })
const rows = ref<Question[]>([])
const total = ref(0)
const loading = ref(false)
const error = ref('')
const startingQid = ref<string | null>(null)
let requestSeq = 0

const moduleOptions = MODULES.map((name) => ({ label: name, value: name }))
const difficultyOptions = DIFFICULTIES.map((value) => ({
  label: difficultyLabel(value),
  value,
}))
const sortOptions = [
  { label: '默认顺序', value: 'default' },
  { label: '按题号', value: 'qid' },
  { label: '按难度', value: 'difficulty' },
  { label: '按模块', value: 'module' },
]

/** 二级分类选项来自已加载结果（后端无独立字典端点）。 */
const secondLevelOptions = computed(() => {
  const seen = new Set<string>()
  for (const row of rows.value) {
    if (row.second_level) seen.add(row.second_level)
  }
  return [...seen].map((value) => ({ label: value, value }))
})

const difficultyRank: Record<string, number> = { easy: 0, medium: 1, hard: 2 }
const moduleRank = new Map<string, number>(MODULES.map((name, index) => [name, index]))

/** 前端排序：后端只提供过滤与分页。 */
const sortedRows = computed<Question[]>(() => {
  const list = [...rows.value]
  switch (filters.sort) {
    case 'qid':
      return list.sort((a, b) => a.qid.localeCompare(b.qid, 'zh-CN'))
    case 'difficulty':
      return list.sort(
        (a, b) => (difficultyRank[a.difficulty ?? ''] ?? 9) - (difficultyRank[b.difficulty ?? ''] ?? 9),
      )
    case 'module':
      return list.sort(
        (a, b) => (moduleRank.get(a.module ?? '') ?? 99) - (moduleRank.get(b.module ?? '') ?? 99),
      )
    default:
      return list
  }
})

function difficultyTone(value: string | null | undefined): 'success' | 'warning' | 'error' {
  if (value === 'easy') return 'success'
  if (value === 'hard') return 'error'
  return 'warning'
}

async function fetchList(): Promise<void> {
  const seq = ++requestSeq
  loading.value = true
  error.value = ''
  try {
    const result = await questionsApi.list({
      q: filters.q || undefined,
      module: filters.module ?? undefined,
      second_level: filters.secondLevel ?? undefined,
      limit: filters.pageSize,
      offset: (filters.page - 1) * filters.pageSize,
    })
    if (seq !== requestSeq) return
    rows.value = result.items
    total.value = result.total
  } catch (err) {
    if (seq !== requestSeq) return
    rows.value = []
    total.value = 0
    error.value = err instanceof ApiError ? err.message : '题库加载失败'
  } finally {
    if (seq === requestSeq) loading.value = false
  }
}

/** 筛选条件写入 URL，刷新后恢复；默认值不写，保持地址干净。 */
function syncQuery(): void {
  const query: Record<string, string> = {}
  if (filters.q) query.q = filters.q
  if (filters.module) query.module = filters.module
  if (filters.secondLevel) query.second_level = filters.secondLevel
  if (filters.difficulty) query.difficulty = filters.difficulty
  if (filters.sort !== DEFAULTS.sort) query.sort = filters.sort
  if (filters.page !== DEFAULTS.page) query.page = String(filters.page)
  if (filters.pageSize !== DEFAULTS.pageSize) query.pageSize = String(filters.pageSize)
  const next = JSON.stringify(query)
  const current = JSON.stringify(
    Object.fromEntries(Object.entries(route.query).map(([key, value]) => [key, String(value)])),
  )
  if (next !== current) void router.replace({ query })
}

function readQuery(): void {
  const query = route.query
  const text = (key: string): string => (typeof query[key] === 'string' ? String(query[key]) : '')
  const page = Number(text('page'))
  const pageSize = Number(text('pageSize'))
  filters.q = text('q')
  filters.module = text('module') || null
  filters.secondLevel = text('second_level') || null
  filters.difficulty = text('difficulty') || null
  filters.sort = text('sort') || DEFAULTS.sort
  filters.page = Number.isFinite(page) && page > 0 ? page : DEFAULTS.page
  filters.pageSize = Number.isFinite(pageSize) && pageSize > 0 ? pageSize : DEFAULTS.pageSize
}

function resetFilters(): void {
  Object.assign(filters, { ...DEFAULTS })
  void fetchList()
}

function onSearch(value: string): void {
  filters.q = value
  filters.page = 1
  void fetchList()
}

function onFilterChange(): void {
  filters.page = 1
  void fetchList()
}

function goDetail(row: Question): void {
  void router.push({ name: 'question-detail', params: { qid: row.qid } })
}

async function practiceOne(row: Question): Promise<void> {
  startingQid.value = row.qid
  try {
    const session = await practiceApi.start({ mode: 'practice', qid: row.qid, limit: 1 })
    await router.push({ name: 'practice-session', params: { sessionId: session.id } })
  } catch (err) {
    message.error(err instanceof ApiError ? err.message : '创建练习失败')
  } finally {
    startingQid.value = null
  }
}

watch(
  () => [filters.q, filters.module, filters.secondLevel, filters.difficulty, filters.sort, filters.page, filters.pageSize],
  () => {
    syncQuery()
  },
)

onMounted(() => {
  readQuery()
  void fetchList()
})
</script>

<template>
  <div>
    <PageHeader title="题库中心" subtitle="按模块、二级考点与难度检索真题，点击任意行查看详情与解析">
      <template #extra>
        <NButton secondary type="primary" @click="resetFilters">清除筛选</NButton>
      </template>
    </PageHeader>

    <FilterPanel>
      <template #filters>
        <SearchBar
          :model-value="filters.q"
          placeholder="搜索题干关键词"
          :loading="loading"
          @update:model-value="(value: string) => (filters.q = value)"
          @search="onSearch"
        />
        <NSelect
          v-model:value="filters.module"
          class="w-40"
          placeholder="全部模块"
          clearable
          :options="moduleOptions"
          @update:value="onFilterChange"
        />
        <NSelect
          v-model:value="filters.secondLevel"
          class="w-40"
          placeholder="全部二级考点"
          clearable
          :options="secondLevelOptions"
          @update:value="onFilterChange"
        />
        <NSelect
          v-model:value="filters.difficulty"
          class="w-32"
          placeholder="全部难度"
          clearable
          :options="difficultyOptions"
          @update:value="onFilterChange"
        />
      </template>
      <template #actions>
        <NSelect v-model:value="filters.sort" class="w-36" :options="sortOptions" />
        <NButton quaternary @click="fetchList">
          <template #icon>
            <n-icon :component="SearchOutline" />
          </template>
          刷新
        </NButton>
      </template>
    </FilterPanel>

    <div class="mb-4 grid grid-cols-2 gap-4 lg:grid-cols-4">
      <StatCard label="命中题目" :value="formatNumber(total)" hint="当前筛选条件" />
      <StatCard label="本页题数" :value="formatNumber(rows.length)" tone="success" />
      <StatCard label="当前模块" :value="filters.module ?? '全部'" tone="warning" />
      <StatCard label="当前难度" :value="filters.difficulty ? difficultyLabel(filters.difficulty) : '全部'" tone="error" />
    </div>

    <div class="rounded border border-border bg-card shadow-card">
      <LoadingState v-if="loading && rows.length === 0" message="正在加载题目…" />
      <ErrorState v-else-if="error" :message="error" @retry="fetchList" />
      <EmptyState v-else-if="sortedRows.length === 0" message="没有符合条件的题目，试试放宽筛选条件" />
      <template v-else>
        <table class="w-full table-fixed text-sm">
          <thead class="border-b border-border text-left text-xs text-muted">
            <tr>
              <th class="w-24 px-4 py-3 font-medium">题号</th>
              <th class="px-4 py-3 font-medium">题干</th>
              <th class="w-40 px-4 py-3 font-medium">模块 / 二级</th>
              <th class="w-20 px-4 py-3 font-medium">难度</th>
              <th class="w-32 px-4 py-3 font-medium">来源</th>
              <th class="w-24 px-4 py-3 font-medium">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="row in sortedRows"
              :key="row.qid"
              class="cursor-pointer border-b border-border/60 transition-colors last:border-0 hover:bg-slate-50"
              @click="goDetail(row)"
            >
              <td class="px-4 py-3 font-mono text-xs text-muted">{{ row.qid }}</td>
              <td class="px-4 py-3">
                <p class="truncate text-ink">{{ row.stem }}</p>
              </td>
              <td class="px-4 py-3 text-xs text-muted">
                <p class="truncate">{{ row.module ?? '未分类' }}</p>
                <p class="truncate">{{ row.second_level ?? '—' }}</p>
              </td>
              <td class="px-4 py-3">
                <NTag size="small" :type="difficultyTone(row.difficulty)" :bordered="false">
                  {{ difficultyLabel(row.difficulty) }}
                </NTag>
              </td>
              <td class="truncate px-4 py-3 text-xs text-muted">{{ row.source ?? '—' }}</td>
              <td class="px-4 py-3">
                <NButton
                  size="tiny"
                  secondary
                  type="primary"
                  :loading="startingQid === row.qid"
                  @click.stop="practiceOne(row)"
                >
                  练这题
                </NButton>
              </td>
            </tr>
          </tbody>
        </table>
        <Pagination
          v-model:page="filters.page"
          v-model:page-size="filters.pageSize"
          :total="total"
          @update:page="fetchList"
          @update:page-size="onFilterChange"
        />
      </template>
    </div>
  </div>
</template>
