<script setup lang="ts">
import { computed, ref } from 'vue'
import { NSpin } from 'naive-ui'
import { useChart } from '@/composables/useChart'
import EmptyState from '@/components/common/EmptyState.vue'

interface TrendPoint {
  date: string
  answered: number
  correct: number
}

const props = withDefaults(
  defineProps<{ data: TrendPoint[]; loading?: boolean }>(),
  { loading: false },
)

const el = ref<HTMLElement | null>(null)

const hasData = computed(() => props.data.length > 0)

const option = computed(() => ({
  tooltip: { trigger: 'axis' },
  legend: { data: ['答题数', '答对数'], textStyle: { color: '#64748B' } },
  grid: { left: 12, right: 16, top: 40, bottom: 8, containLabel: true },
  xAxis: {
    type: 'category',
    data: props.data.map((d) => d.date),
    axisLine: { lineStyle: { color: '#E2E8F0' } },
    axisLabel: { color: '#64748B' },
  },
  yAxis: {
    type: 'value',
    splitLine: { lineStyle: { color: '#E2E8F0' } },
    axisLabel: { color: '#64748B' },
  },
  series: [
    {
      name: '答题数',
      type: 'line',
      smooth: true,
      symbolSize: 6,
      data: props.data.map((d) => d.answered),
      itemStyle: { color: '#2563EB' },
      lineStyle: { color: '#2563EB', width: 2 },
    },
    {
      name: '答对数',
      type: 'line',
      smooth: true,
      symbolSize: 6,
      data: props.data.map((d) => d.correct),
      itemStyle: { color: '#16A34A' },
      lineStyle: { color: '#16A34A', width: 2 },
    },
  ],
}))

useChart(el, () => option.value)
</script>

<template>
  <div class="relative h-72 w-full min-w-0">
    <n-spin v-if="loading" class="!h-full !w-full" content-class="h-full w-full" />
    <div v-else-if="hasData" ref="el" class="h-full w-full min-w-0" />
    <EmptyState v-else message="暂无趋势数据" />
  </div>
</template>
