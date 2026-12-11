<script setup lang="ts">
import { computed, ref } from 'vue'
import * as echarts from 'echarts/core'
import { RadarChart } from 'echarts/charts'
import { RadarComponent } from 'echarts/components'
import { NSpin } from 'naive-ui'
import { useChart } from '@/composables/useChart'
import EmptyState from '@/components/common/EmptyState.vue'

// useChart.ts only registers line/bar/pie; radar needs its own registration here.
echarts.use([RadarChart, RadarComponent])

interface AbilityPoint {
  module: string
  accuracy: number
}

const props = withDefaults(
  defineProps<{ data: AbilityPoint[]; loading?: boolean }>(),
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
  tooltip: {},
  radar: {
    indicator: props.data.map((d) => ({ name: d.module, max: 100 })),
    radius: '65%',
    axisName: { color: '#64748B' },
    splitLine: { lineStyle: { color: '#E2E8F0' } },
    splitArea: { areaStyle: { color: ['rgba(37, 99, 235, 0.02)', 'rgba(37, 99, 235, 0.04)'] } },
    axisLine: { lineStyle: { color: '#E2E8F0' } },
  },
  series: [
    {
      type: 'radar',
      symbolSize: 5,
      data: [
        {
          value: props.data.map((d) => toPercent(d.accuracy)),
          name: '正确率(%)',
          itemStyle: { color: '#2563EB' },
          lineStyle: { color: '#2563EB', width: 2 },
          areaStyle: { color: 'rgba(37, 99, 235, 0.18)' },
        },
      ],
    },
  ],
}))

useChart(el, () => option.value)
</script>

<template>
  <div class="relative h-72 w-full min-w-0">
    <n-spin v-if="loading" class="!h-full !w-full" content-class="h-full w-full" />
    <div v-else-if="hasData" ref="el" class="h-full w-full min-w-0" />
    <EmptyState v-else message="暂无能力数据" />
  </div>
</template>
