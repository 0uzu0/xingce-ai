<script setup lang="ts">
import { computed, ref } from 'vue'
import { NSpin } from 'naive-ui'
import { useChart } from '@/composables/useChart'
import EmptyState from '@/components/common/EmptyState.vue'

interface WeakPoint {
  name: string
  accuracy: number
  count: number
}

const props = withDefaults(
  defineProps<{ data: WeakPoint[]; loading?: boolean }>(),
  { loading: false },
)

const el = ref<HTMLElement | null>(null)

const hasData = computed(() => props.data.length > 0)

/** Normalize accuracy: fractions (<=1) are treated as a ratio and scaled to percent. */
function toPercent(value: number): number {
  if (value <= 1) return Math.round(value * 100)
  return Math.round(value)
}

/** Sorted by accuracy ascending (weakest points first), inverted axis puts them on top. */
const sorted = computed(() =>
  [...props.data].sort((a, b) => a.accuracy - b.accuracy),
)

const option = computed(() => ({
  tooltip: {
    trigger: 'axis',
    axisPointer: { type: 'shadow' },
    formatter: (params: unknown) => {
      const list = Array.isArray(params) ? params : []
      const first = list[0] as { name?: string; value?: number; dataIndex?: number } | undefined
      if (!first || first.dataIndex === undefined) return ''
      const item = sorted.value[first.dataIndex]
      const name = item?.name ?? first.name ?? ''
      const pct = first.value ?? 0
      const count = item?.count ?? 0
      return `${name}<br/>正确率：${pct}%<br/>刷题量：${count}`
    },
  },
  grid: { left: 12, right: 32, top: 16, bottom: 8, containLabel: true },
  xAxis: {
    type: 'value',
    max: 100,
    splitLine: { lineStyle: { color: '#E2E8F0' } },
    axisLabel: { color: '#64748B', formatter: '{value}%' },
  },
  yAxis: {
    type: 'category',
    inverse: true,
    data: sorted.value.map((d) => d.name),
    axisLine: { lineStyle: { color: '#E2E8F0' } },
    axisLabel: { color: '#64748B' },
  },
  series: [
    {
      name: '正确率(%)',
      type: 'bar',
      barMaxWidth: 18,
      data: sorted.value.map((d) => toPercent(d.accuracy)),
      itemStyle: {
        borderRadius: [0, 4, 4, 0],
        color: (p: { dataIndex: number }) => {
          const v = toPercent(sorted.value[p.dataIndex]?.accuracy ?? 0)
          if (v < 50) return '#EF4444'
          if (v < 70) return '#F59E0B'
          return '#2563EB'
        },
      },
      label: { show: true, position: 'right', formatter: '{c}%', color: '#64748B', fontSize: 11 },
    },
  ],
}))

useChart(el, () => option.value)
</script>

<template>
  <div class="relative h-72 w-full min-w-0">
    <n-spin v-if="loading" class="!h-full !w-full" content-class="h-full w-full" />
    <div v-else-if="hasData" ref="el" class="h-full w-full min-w-0" />
    <EmptyState v-else message="暂无薄弱点数据" />
  </div>
</template>
