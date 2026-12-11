<script setup lang="ts">
import { computed } from 'vue'

const props = withDefaults(
  defineProps<{
    current: number
    total: number
    label?: string
  }>(),
  { label: '' },
)

const percent = computed(() => {
  if (props.total <= 0) return 0
  return Math.min(100, Math.round((props.current / props.total) * 100))
})

const text = computed(() => `${props.current} / ${props.total}`)
</script>

<template>
  <div class="w-full min-w-0">
    <div class="mb-1.5 flex items-center justify-between gap-2 text-xs text-muted">
      <span class="truncate">{{ label }}</span>
      <span class="shrink-0 font-medium text-ink">{{ text }}</span>
    </div>
    <div
      class="h-2 w-full overflow-hidden rounded-full bg-slate-100"
      role="progressbar"
      :aria-valuenow="percent"
      aria-valuemin="0"
      aria-valuemax="100"
    >
      <div
        class="h-full rounded-full transition-[width] duration-300"
        :style="{ width: percent + '%', background: 'var(--color-primary)' }"
      />
    </div>
  </div>
</template>
