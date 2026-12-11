<script setup lang="ts">
import { computed, ref } from 'vue'
import { NSpin } from 'naive-ui'
import { useChart } from '@/composables/useChart'
import EmptyState from '@/components/common/EmptyState.vue'

interface TimePoint {
  date: string
  minutes: number
}

const props = withDefaults(
  defineProps<{ data: TimePoint[]; loading?: boolean }>(),
  { loading: false },
)

const el = ref<HTMLElement | null>(null)

const hasData = computed(() => props.data.length > 0)

const option = computed(() => ({
  tooltip: { trigger: 'axis', valueFormatter: (v: unknown) => `${v} 分钟` },
  grid: { left: 12, right: 16, top: 24, bottom: 8, containLabel: true },
  xAxis: {
    type: 'category',
    boundaryGap: false,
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
      name: '用时(分钟)',
      type: 'line',
      smooth: true,
      symbolSize: 6,
      data: props.data.map((d) => d.minutes),
      itemStyle: { color: '#2563EB' },
      lineStyle: { color: '#2563EB', width: 2 },
      areaStyle: {
        color: {
          type: 'linear',
          x: 0,
          y: 0,
          x2: 0,
          y2: 1,
          colorStops: [
            { offset: 0, color: 'rgba(37, 99, 235, 0.25)' },
            { offset: 1, color: 'rgba(37, 99, 235, 0.02)' },
          ],
        },
      },
    },
  ],
}))

useChart(el, () => option.value)
</script>

<template>
  <div class="relative h-72 w-full min-w-0">
    <n-spin v-if="loading" class="!h-full !w-full" content-class="h-full w-full" />
    <div v-else-if="hasData" ref="el" class="h-full w-full min-w-0" />
    <EmptyState v-else message="暂无用时数据" />
  </div>
</template>
