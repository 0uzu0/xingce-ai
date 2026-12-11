<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { NButton, NRadioButton, NRadioGroup, useMessage } from 'naive-ui'
import { ApiError } from '@/api'
import * as dashboardApi from '@/api/dashboard'
import type { UserStats } from '@/types/api'
import PageHeader from '@/components/common/PageHeader.vue'
import StatCard from '@/components/common/StatCard.vue'
import DataCard from '@/components/common/DataCard.vue'
import DataTable, { type DataTableColumn } from '@/components/common/DataTable.vue'
import LoadingState from '@/components/common/LoadingState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import TrendLineChart from '@/components/charts/TrendLineChart.vue'
import ModuleBarChart from '@/components/charts/ModuleBarChart.vue'
import AbilityRadarChart from '@/components/charts/AbilityRadarChart.vue'
import TimeSpentChart from '@/components/charts/TimeSpentChart.vue'
import WeakPointChart from '@/components/charts/WeakPointChart.vue'
import { formatDate, formatNumber, formatPercent } from '@/utils/format'

interface ModulePoint {
  module: string
  accuracy: number
  answered: number
}

type ModuleMode = 'accuracy' | 'answered' | 'empty'

interface TimePoint {
  date: string
  minutes: number
}

interface WeakPoint {
  name: string
  accuracy: number
  count: number
}

type RangeDays = 7 | 30 | 90

const message = useMessage()
const router = useRouter()

const rangeDays = ref<RangeDays>(30)
const loading = ref(true)
const stats = ref<UserStats | null>(null)
const error = ref('')

const rangeOptions: { label: string; value: RangeDays }[] = [
  { label: '近 7 天', value: 7 },
  { label: '近 30 天', value: 30 },
  { label: '近 90 天', value: 90 },
]

function errorText(value: unknown, fallback: string): string {
  return value instanceof ApiError ? value.message : fallback
}

/* ---------------- 派生数据 ---------------- */

const answeredTotal = computed(() => stats.value?.total_answers ?? stats.value?.answered ?? 0)
const correctTotal = computed(() => {
  const value = stats.value?.correct
  return typeof value === 'number' ? value : null
})

const sessionTotal = computed(() => {
  const value = stats.value
  if (!value) return 0
  if (typeof value.total_sessions === 'number') return value.total_sessions
  const legacy = value.sessions
  return typeof legacy === 'number' ? legacy : 0
})

const trendData = computed(() => stats.value?.daily ?? [])

/**
 * by_module 兼容两种后端形态：
 * - 契约形态 `{ 模块: 0–1 正确率 }`；
 * - 旧形态 `{ 模块: 答题数 }`。
 * 判定方式：所有值都落在 0–1 视为正确率形态，否则视为答题量形态。
 * 优先使用后端提供的 by_module_detail（同时含题量与正确率）。
 */
function readByModule(raw: Record<string, number> | undefined): {
  points: ModulePoint[]
  mode: ModuleMode
} {
  const detail = stats.value?.by_module_detail
  if (Array.isArray(detail) && detail.length > 0) {
    return {
      points: detail.map((item) => ({
        module: item.module,
        accuracy: item.accuracy,
        answered: item.answered,
      })),
      mode: 'accuracy',
    }
  }
  const entries = Object.entries(raw ?? {}).filter(([, value]) => Number.isFinite(value))
  if (entries.length === 0) return { points: [], mode: 'empty' }
  const accuracyShape = entries.every(([, value]) => value >= 0 && value <= 1)
  return {
    points: entries.map(([module, value]) => ({
      module,
      accuracy: accuracyShape ? value : 0,
      answered: accuracyShape ? 0 : Math.round(value),
    })),
    mode: accuracyShape ? 'accuracy' : 'answered',
  }
}

const moduleStats = computed(() => readByModule(stats.value?.by_module))
const modulePoints = computed(() => moduleStats.value.points)
const moduleMode = computed(() => moduleStats.value.mode)

/** 雷达图只需要正确率：正确率形态才渲染，避免把答题量当成正确率。 */
const radarData = computed(() =>
  moduleMode.value === 'accuracy'
    ? modulePoints.value.map((item) => ({ module: item.module, accuracy: item.accuracy }))
    : [],
)

const timeSpentData = computed<TimePoint[]>(() => {
  const raw = stats.value?.time_spent
  if (!raw) return []
  return Object.entries(raw)
    .map(([date, minutes]) => ({ date, minutes: Number(minutes) }))
    .filter((item) => Number.isFinite(item.minutes))
    .sort((a, b) => a.date.localeCompare(b.date))
})

const weakPointData = computed<WeakPoint[]>(() => {
  const raw = stats.value?.weak_points
  if (!Array.isArray(raw)) return []
  const points: WeakPoint[] = []
  for (const item of raw) {
    if (typeof item.accuracy !== 'number') continue
    points.push({
      name: item.name ?? item.point ?? '未命名考点',
      accuracy: item.accuracy,
      count: typeof item.count === 'number' ? item.count : 0,
    })
  }
  return points
})

/** 明细表：按模块分组的答题数 / 正确率。缺失维度显示 "--"，不补假数据。 */
const tableRows = computed<Record<string, unknown>[]>(() =>
  modulePoints.value.map((item) => ({
    id: item.module,
    module: item.module,
    answered: moduleMode.value === 'accuracy' ? '--' : item.answered,
    accuracy: moduleMode.value === 'answered' ? '--' : formatPercent(item.accuracy),
  })),
)

const tableColumns: DataTableColumn[] = [
  { key: 'module', title: '模块' },
  { key: 'answered', title: '答题数', width: 120 },
  { key: 'accuracy', title: '正确率', width: 120 },
]

const hasExportData = computed(() => tableRows.value.length > 0)

/** 是否已经是可选的最长时间范围：用来区分「无数据」与「筛选无结果」。 */
const isWidestRange = computed(() => rangeDays.value === 90)

const tableEmptyMessage = computed(() =>
  isWidestRange.value
    ? '还没有答题记录，完成一次练习后这里会显示各模块明细'
    : `近 ${rangeDays.value} 天没有答题记录，试试切换到更长的时间范围`,
)

function goPractice(): void {
  void router.push({ name: 'practice' })
}

/* ---------------- 加载 ---------------- */

async function load() {
  loading.value = true
  error.value = ''
  try {
    stats.value = await dashboardApi.stats(rangeDays.value)
  } catch (err) {
    error.value = errorText(err, '学习统计加载失败')
  } finally {
    loading.value = false
  }
}

watch(rangeDays, () => {
  void load()
})

function onRangeChange(value: string | number) {
  if (value === 7 || value === 30 || value === 90) rangeDays.value = value
}

onMounted(load)

/* ---------------- CSV 导出 ---------------- */

function escapeCell(value: unknown): string {
  const text = String(value ?? '')
  if (/[",\n]/.test(text)) return `"${text.replace(/"/g, '""')}"`
  return text
}

function exportCsv() {
  if (!hasExportData.value) {
    message.warning('暂无可导出的统计数据')
    return
  }
  const header = ['模块', '答题数', '正确率']
  const lines = [header, ...tableRows.value.map((row) => [row.module, row.answered, row.accuracy])]
  const content = lines.map((line) => line.map(escapeCell).join(',')).join('\r\n')
  const blob = new Blob([`\uFEFF${content}`], { type: 'text/csv;charset=utf-8;' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `xingce-stats-${formatDate(new Date(), 'YYYY-MM-DD')}.csv`
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  URL.revokeObjectURL(url)
  message.success('已导出 CSV')
}
</script>

<template>
  <div class="min-w-0">
    <PageHeader title="学习统计" subtitle="数据来自你的真实答题记录，切换时间范围查看变化">
      <template #extra>
        <NRadioGroup :value="rangeDays" size="small" @update:value="onRangeChange">
          <NRadioButton v-for="option in rangeOptions" :key="option.value" :value="option.value">
            {{ option.label }}
          </NRadioButton>
        </NRadioGroup>
        <NButton size="small" secondary type="primary" :disabled="!hasExportData" @click="exportCsv">
          导出 CSV
        </NButton>
      </template>
    </PageHeader>

    <LoadingState v-if="loading" message="正在加载学习统计…" />
    <ErrorState v-else-if="error" :message="error" @retry="load" />

    <template v-else>
      <!-- 顶部四张统计卡 -->
      <div class="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="答题数" :value="formatNumber(answeredTotal)" :hint="`近 ${rangeDays} 天`" />
        <StatCard
          label="正确数"
          :value="correctTotal === null ? '--' : formatNumber(correctTotal)"
          tone="success"
          hint="答对的题目数"
        />
        <StatCard label="正确率" :value="formatPercent(stats?.accuracy)" tone="warning" hint="正确数 / 答题数" />
        <StatCard label="学习场次" :value="formatNumber(sessionTotal)" tone="primary" hint="练习 + 模考" />
      </div>

      <!-- 图表：2 列 -->
      <div class="mt-5 grid grid-cols-1 gap-5 xl:grid-cols-2">
        <DataCard class="min-w-0 p-5">
          <h2 class="mb-3 text-base font-bold text-ink">每日答题趋势</h2>
          <TrendLineChart :data="trendData" />
          <div v-if="!loading && trendData.length === 0" class="flex justify-center">
            <NButton size="small" secondary type="primary" @click="goPractice">去练习</NButton>
          </div>
        </DataCard>

        <DataCard class="min-w-0 p-5">
          <h2 class="mb-3 text-base font-bold text-ink">科目正确率</h2>
          <ModuleBarChart :data="modulePoints" />
          <p v-if="moduleMode === 'answered'" class="mt-2 text-xs text-muted">
            当前统计接口只返回各模块答题量，模块正确率待后端补充后展示。
          </p>
          <p v-else-if="moduleMode === 'accuracy'" class="mt-2 text-xs text-muted">
            当前统计接口只返回各模块正确率，模块答题量待后端补充后展示。
          </p>
        </DataCard>

        <DataCard class="min-w-0 p-5">
          <h2 class="mb-3 text-base font-bold text-ink">模块能力雷达</h2>
          <AbilityRadarChart :data="radarData" />
          <p v-if="moduleMode === 'answered'" class="mt-2 text-xs text-muted">
            模块正确率暂未由接口返回，雷达图暂无法绘制。
          </p>
        </DataCard>

        <DataCard class="min-w-0 p-5">
          <h2 class="mb-3 text-base font-bold text-ink">学习时间统计</h2>
          <TimeSpentChart :data="timeSpentData" />
          <p v-if="timeSpentData.length === 0" class="mt-2 text-xs text-muted">
            接口尚未返回 time_spent 字段，暂无可展示的用时数据。
          </p>
        </DataCard>

        <DataCard class="min-w-0 p-5 xl:col-span-2">
          <h2 class="mb-3 text-base font-bold text-ink">考点薄弱分布</h2>
          <WeakPointChart :data="weakPointData" />
          <p v-if="weakPointData.length === 0" class="mt-2 text-xs text-muted">
            接口尚未返回 weak_points 字段，暂无可展示的薄弱点数据。
          </p>
        </DataCard>
      </div>

      <!-- 明细表 -->
      <DataCard class="mt-5 min-w-0 p-5">
        <div class="mb-3 flex items-center justify-between gap-2">
          <h2 class="text-base font-bold text-ink">明细表</h2>
          <span class="text-xs text-muted">按模块分组</span>
        </div>
        <DataTable v-if="tableRows.length > 0" :columns="tableColumns" :rows="tableRows" />
        <template v-else>
          <EmptyState :message="tableEmptyMessage" />
          <div class="flex flex-wrap justify-center gap-2">
            <NButton v-if="!isWidestRange" size="small" secondary type="primary" @click="rangeDays = 90">
              查看近 90 天
            </NButton>
            <NButton size="small" type="primary" @click="goPractice">去练习</NButton>
          </div>
        </template>
      </DataCard>
    </template>
  </div>
</template>
