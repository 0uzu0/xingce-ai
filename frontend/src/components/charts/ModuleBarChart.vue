<script setup lang="ts">
import { computed, ref } from 'vue'
import { NSpin } from 'naive-ui'
import { useChart } from '@/composables/useChart'
import EmptyState from '@/components/common/EmptyState.vue'

interface ModuleStat {
  module: string
  accuracy: number
  answered: number
}

const props = withDefaults(
  defineProps<{ data: ModuleStat[]; loading?: boolean }>(),
  { loading: false },
)

const el = ref<HTMLElement | null>(null)

const hasData = computed(() => props.data.length > 0)

/** Normalize accuracy: fractions (<=1) are treated as a ratio and scaled to percent. */
function toPercent(value: number): number {
  if (value <= 1) return Math.round(value * 100)
  return Math.round(value)
}

const option = computed(() => ({
  tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
  legend: { data: ['答题数', '正确率(%)'], textStyle: { color: '#64748B' } },
  grid: { left: 12, right: 16, top: 40, bottom: 8, containLabel: true },
  xAxis: {
    type: 'category',
    data: props.data.map((d) => d.module),
    axisLine: { lineStyle: { color: '#E2E8F0' } },
    axisLabel: { color: '#64748B', interval: 0, rotate: props.data.length > 6 ? 30 : 0 },
  },
  yAxis: [
    {
      type: 'value',
      name: '答题数',
      splitLine: { lineStyle: { color: '#E2E8F0' } },
      axisLabel: { color: '#64748B' },
    },
    {
      type: 'value',
      name: '正确率(%)',
      max: 100,
      splitLine: { show: false },
      axisLabel: { color: '#64748B' },
    },
  ],
  series: [
    {
      name: '答题数',
      type: 'bar',
      barMaxWidth: 28,
      itemStyle: { color: '#2563EB', borderRadius: [4, 4, 0, 0] },
      data: props.data.map((d) => d.answered),
    },
    {
      name: '正确率(%)',
      type: 'bar',
      yAxisIndex: 1,
      barMaxWidth: 28,
      itemStyle: { color: '#16A34A', borderRadius: [4, 4, 0, 0] },
      data: props.data.map((d) => toPercent(d.accuracy)),
    },
  ],
}))

useChart(el, () => option.value)
</script>

<template>
  <div class="relative h-72 w-full min-w-0">
    <n-spin v-if="loading" class="!h-full !w-full" content-class="h-full w-full" />
    <div v-else-if="hasData" ref="el" class="h-full w-full min-w-0" />
    <EmptyState v-else message="暂无模块数据" />
  </div>
</template>
