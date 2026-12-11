<script setup lang="ts">
import { computed, h, onMounted, ref } from 'vue'
import { NButton, NDataTable, NDescriptions, NDescriptionsItem, NInput, NTag, useMessage, type DataTableColumns } from 'naive-ui'
import * as adminApi from '@/api/admin'
import { ApiError } from '@/api'
import type { UpdateReport } from '@/types/api'
import PageHeader from '@/components/common/PageHeader.vue'
import StatCard from '@/components/common/StatCard.vue'
import DataCard from '@/components/common/DataCard.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import LoadingState from '@/components/common/LoadingState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import { formatDate, formatNumber } from '@/utils/format'

const message = useMessage()
const reports = ref<UpdateReport[]>([])
const loading = ref(true)
const error = ref('')
const search = ref('')
const selected = ref<UpdateReport | null>(null)
const showDetail = ref(false)

function label(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—'
  if (typeof value === 'string' || typeof value === 'number') return String(value)
  if (typeof value === 'boolean') return value ? '是' : '否'
  return JSON.stringify(value)
}

function reportId(report: UpdateReport): number | string {
  return report.id
}

function reportTitle(report: UpdateReport): string {
  return report.report_no ? `报告 #${report.report_no}` : `报告 #${report.id}`
}

function repositoryName(report: UpdateReport): string {
  return label(report.repository)
}

const filtered = computed(() => {
  const keyword = search.value.trim().toLowerCase()
  if (!keyword) return reports.value
  return reports.value.filter((report) => {
    return [report.report_no, report.repository, report.base_commit, report.head_commit]
      .map((value) => label(value).toLowerCase())
      .some((value) => value.includes(keyword))
  })
})

function countLabel(record: Record<string, unknown> | null | undefined, key: string): string {
  if (!record) return '—'
  const value = record[key]
  return value === null || value === undefined ? '—' : String(value)
}

function countCell(record: Record<string, unknown> | null | undefined): string {
  if (!record) return '—'
  return Object.entries(record)
    .map(([key, value]) => `${key}: ${value ?? 0}`)
    .join(' · ') || '—'
}

const columns = computed<DataTableColumns<UpdateReport>>(() => [
  { title: '报告号', key: 'report_no', width: 140, render: (row) => reportTitle(row) },
  {
    title: '仓库',
    key: 'repository',
    minWidth: 180,
    ellipsis: { tooltip: true },
    render: (row) => repositoryName(row),
  },
  {
    title: 'commit',
    key: 'commits',
    minWidth: 240,
    ellipsis: { tooltip: true },
    render: (row) => `${label(row.base_commit).slice(0, 12)} → ${label(row.head_commit).slice(0, 12)}`,
  },
  {
    title: '新增',
    key: 'added',
    width: 80,
    render: (row) => countLabel(row.counts, 'added'),
  },
  {
    title: '修改',
    key: 'modified',
    width: 80,
    render: (row) => countLabel(row.counts, 'modified'),
  },
  {
    title: '蒸馏/异常',
    key: 'distill',
    width: 150,
    ellipsis: { tooltip: true },
    render: (row) => {
      const exceptions = row.exceptions
      const count = Array.isArray(exceptions) ? exceptions.length : exceptions ? 1 : 0
      return h('span', { class: count > 0 ? 'text-error' : 'text-ink' }, `${countLabel(row.distill, 'total')} / ${count}`)
    },
  },
  { title: '创建时间', key: 'created_at', width: 160, render: (row) => formatDate(row.created_at as string | null | undefined) || '—' },
  {
    title: '操作',
    key: 'actions',
    width: 100,
    fixed: 'right',
    render: (row) =>
      h(
        NButton,
        { size: 'tiny', quaternary: true, type: 'primary', onClick: () => openDetail(row) },
        { default: () => '详情' },
      ),
  },
])

const stats = computed(() => {
  const total = reports.value.length
  const totalAdded = reports.value.reduce((sum, report) => sum + Number(report.counts?.added ?? 0), 0)
  const totalModified = reports.value.reduce((sum, report) => sum + Number(report.counts?.modified ?? 0), 0)
  const exceptions = reports.value.reduce((sum, report) => {
    const value = report.exceptions
    return sum + (Array.isArray(value) ? value.length : value ? 1 : 0)
  }, 0)
  return [
    { label: '更新报告', value: formatNumber(total), hint: '全部', tone: 'primary' as const },
    { label: '新增题目', value: formatNumber(totalAdded), hint: 'added', tone: 'success' as const },
    { label: '修改题目', value: formatNumber(totalModified), hint: 'modified', tone: 'info' as const },
    { label: '异常记录', value: formatNumber(exceptions), hint: 'exceptions', tone: 'warning' as const },
  ]
})

async function load() {
  loading.value = true
  error.value = ''
  try {
    const result = await adminApi.updateReports()
    reports.value = result.items
  } catch (e) {
    reports.value = []
    error.value = e instanceof ApiError ? e.message : '加载更新报告失败'
  } finally {
    loading.value = false
  }
}

function openDetail(report: UpdateReport) {
  selected.value = report
  showDetail.value = true
}

function openSyncView() {
  void message.info('请前往「题库同步」页查看 commit 与文件 hash 差异')
}

onMounted(load)
</script>

<template>
  <div class="min-w-0">
    <PageHeader title="更新报告" subtitle="查看每次同步的 commit、差异统计、蒸馏结果与异常记录">
      <template #extra>
        <n-button size="small" secondary :loading="loading" @click="load">刷新</n-button>
        <n-button size="small" secondary type="primary" @click="openSyncView">查看差异</n-button>
      </template>
    </PageHeader>

    <div class="grid grid-cols-2 gap-3 sm:grid-cols-4">
      <StatCard
        v-for="item in stats"
        :key="item.hint"
        :label="item.label"
        :value="item.value"
        :hint="item.hint"
        :tone="item.tone"
      />
    </div>

    <DataCard class="mt-4">
      <div class="flex flex-wrap items-center justify-between gap-2 border-b border-border px-4 py-3">
        <div class="flex items-center gap-2 text-xs text-muted">
          <span>搜索（报告号 / 仓库 / commit）</span>
          <n-input v-model:value="search" size="small" placeholder="输入关键词过滤" clearable class="w-56" />
        </div>
        <span class="text-xs text-muted">{{ filtered.length }} / {{ reports.length }} 条</span>
      </div>
      <div class="p-4">
        <loading-state v-if="loading" message="正在加载更新报告…" />
        <error-state v-else-if="error" :message="error" @retry="load" />
        <empty-state v-else-if="filtered.length === 0" message="暂无更新报告（后端 /admin/update-reports 未返回数据时显示此状态）" />
        <n-data-table
          v-else
          :columns="columns"
          :data="filtered"
          :row-key="(row: UpdateReport) => reportId(row)"
          :bordered="false"
          size="small"
          :scroll-x="1200"
        />
      </div>
    </DataCard>

    <n-modal v-model:show="showDetail" preset="card" title="更新报告详情" class="w-[min(860px,94vw)]">
      <template v-if="selected">
        <n-descriptions :column="2" bordered size="small" label-placement="left">
          <n-descriptions-item label="报告号">{{ reportTitle(selected) }}</n-descriptions-item>
          <n-descriptions-item label="创建时间">{{ formatDate(selected.created_at as string | null | undefined) || '—' }}</n-descriptions-item>
          <n-descriptions-item label="仓库">{{ repositoryName(selected) }}</n-descriptions-item>
          <n-descriptions-item label="基准 commit">
            <code class="text-xs break-all">{{ label(selected.base_commit) }}</code>
          </n-descriptions-item>
          <n-descriptions-item label="目标 commit" :span="2">
            <code class="text-xs break-all">{{ label(selected.head_commit) }}</code>
          </n-descriptions-item>
          <n-descriptions-item label="变更统计" :span="2">{{ countCell(selected.counts) }}</n-descriptions-item>
          <n-descriptions-item label="蒸馏" :span="2">{{ countCell(selected.distill) }}</n-descriptions-item>
          <n-descriptions-item label="耗时" :span="2">{{ countCell(selected.timing) }}</n-descriptions-item>
          <n-descriptions-item label="影响" :span="2">{{ label(selected.impact) }}</n-descriptions-item>
        </n-descriptions>

        <div class="mt-4">
          <h3 class="mb-2 text-xs font-semibold text-muted">摘要</h3>
          <pre class="max-h-56 overflow-auto whitespace-pre-wrap break-all rounded border border-border bg-slate-50 p-3 text-xs text-ink">{{
            typeof selected.summary === 'string' ? selected.summary : label(selected.summary)
          }}</pre>
        </div>

        <div v-if="selected.exceptions" class="mt-4">
          <h3 class="mb-2 text-xs font-semibold text-error">异常记录</h3>
          <pre class="max-h-56 overflow-auto whitespace-pre-wrap break-all rounded border border-error/30 bg-red-50 p-3 text-xs text-error">{{
            label(selected.exceptions)
          }}</pre>
        </div>
      </template>
    </n-modal>
  </div>
</template>
