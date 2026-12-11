<script setup lang="ts">
import { computed } from 'vue'

const props = withDefaults(
  defineProps<{
    remainingSeconds: number
    warning?: number
  }>(),
  { warning: 300 },
)

/** Parent drives the ticking; this component is display-only. */
const isWarning = computed(() => props.remainingSeconds < props.warning)

const display = computed(() => {
  const total = Math.max(0, Math.floor(props.remainingSeconds))
  const hours = Math.floor(total / 3600)
  const minutes = Math.floor((total % 3600) / 60)
  const seconds = total % 60
  const mm = String(minutes).padStart(2, '0')
  const ss = String(seconds).padStart(2, '0')
  return hours > 0 ? `${String(hours).padStart(2, '0')}:${mm}:${ss}` : `${mm}:${ss}`
})
</script>

<template>
  <div
    class="inline-flex items-center gap-2 rounded-sm border px-3 py-1.5 font-mono text-sm font-bold tabular-nums transition-colors"
    :class="isWarning ? 'border-error bg-[#FEF2F2] text-error' : 'border-border bg-card text-ink'"
    :role="'timer'"
    :aria-label="`剩余时间 ${display}`"
  >
    <span
      class="inline-block h-2 w-2 rounded-full"
      :class="isWarning ? 'animate-pulse bg-error' : 'bg-brand'"
    />
    {{ display }}
  </div>
</template>
