<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { NCard } from 'naive-ui'
import * as echarts from 'echarts/core'
import { api, ApiError } from '@/api'
import { useChart } from '@/composables/useChart'
import PageHeader from '@/components/PageHeader.vue'
import StatePanel from '@/components/StatePanel.vue'
import StatCard from '@/components/StatCard.vue'

interface Stats {
  total_questions?: number
  practiced?: number
  accuracy?: number
  wrong_count?: number
  study_days?: number
  daily?: Array<{ date?: string; count?: number; accuracy?: number }>
  by_type?: Array<{ type?: string; name?: string; count?: number }>
  [key: string]: unknown
}

const loading = ref(true)
const error = ref('')
const stats = ref<Stats | null>(null)
const lineEl = ref<HTMLElement | null>(null)
const barEl = ref<HTMLElement | null>(null)

const lineOption = computed<echarts.EChartsCoreOption>(() => ({
  tooltip: { trigger: 'axis' },
  grid: { left: 40, right: 16, top: 24, bottom: 28 },
  xAxis: { type: 'category', data: (stats.value?.daily || []).map((d) => d.date || ''), axisLabel: { color: '#64748B' } },
  yAxis: { type: 'value', axisLabel: { color: '#64748B' } },
  series: [{
    name: '练习量',
    type: 'line',
    smooth: true,
    data: (stats.value?.daily || []).map((d) => d.count || 0),
    lineStyle: { color: '#2563EB' },
    itemStyle: { color: '#2563EB' },
    areaStyle: { color: 'rgba(37,99,235,0.12)' },
  }],
}))

const barOption = computed<echarts.EChartsCoreOption>(() => ({
  tooltip: { trigger: 'axis' },
  grid: { left: 60, right: 16, top: 24, bottom: 28 },
  xAxis: { type: 'value', axisLabel: { color: '#64748B' } },
  yAxis: {
    type: 'category',
    data: (stats.value?.by_type || []).map((d) => d.type || d.name || ''),
    axisLabel: { color: '#64748B' },
  },
  series: [{
    name: '题量',
    type: 'bar',
    data: (stats.value?.by_type || []).map((d) => d.count || 0),
    itemStyle: { color: '#10B981', borderRadius: [0, 6, 6, 0] },
  }],
}))

useChart(lineEl, () => lineOption.value)
useChart(barEl, () => barOption.value)

async function load() {
  loading.value = true
  error.value = ''
  try {
    stats.value = await api.get<Stats>('/stats')
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '加载统计数据失败'
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="min-w-0">
    <PageHeader label="学习统计" description="来自服务端的练习数据与趋势图表。" />
    <StatePanel :loading="loading" :error="error" :empty="!stats" empty-description="暂无统计数据">
      <div class="mb-5 grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="累计练习" :value="stats?.practiced" suffix="题" tone="blue" />
        <StatCard label="正确率" :value="stats?.accuracy" suffix="%" tone="green" />
        <StatCard label="错题" :value="stats?.wrong_count" suffix="题" tone="amber" />
        <StatCard label="学习天数" :value="stats?.study_days" suffix="天" tone="slate" />
      </div>
      <div class="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <n-card title="每日练习趋势" class="min-w-0 rounded-xl shadow-card">
          <div ref="lineEl" class="h-64 w-full" />
          <p v-if="!stats?.daily?.length" class="mt-2 text-xs text-slate-400">服务端尚未返回 daily 趋势数据</p>
        </n-card>
        <n-card title="题型分布" class="min-w-0 rounded-xl shadow-card">
          <div ref="barEl" class="h-64 w-full" />
          <p v-if="!stats?.by_type?.length" class="mt-2 text-xs text-slate-400">服务端尚未返回 by_type 分布数据</p>
        </n-card>
      </div>
    </StatePanel>
  </div>
</template>
