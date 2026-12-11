<script setup lang="ts">
import { computed } from 'vue'

type Tone = 'primary' | 'success' | 'warning' | 'error' | 'info' | 'default'

const props = withDefaults(
  defineProps<{
    label: string
    value: string | number
    hint?: string
    tone?: Tone
  }>(),
  { hint: '', tone: 'primary' as Tone },
)

const toneColor = computed(() => {
  switch (props.tone) {
    case 'success':
      return 'var(--color-success)'
    case 'warning':
      return 'var(--color-warning)'
    case 'error':
      return 'var(--color-error)'
    default:
      return 'var(--color-primary)'
  }
})

const toneBg = computed(() => {
  switch (props.tone) {
    case 'success':
      return '#F0FDF4'
    case 'warning':
      return '#FFFBEB'
    case 'error':
      return '#FEF2F2'
    default:
      return 'var(--color-primary-light)'
  }
})
</script>

<template>
  <div class="relative overflow-hidden rounded-lg border border-border bg-card p-5 shadow-card">
    <span
      class="absolute inset-y-0 left-0 w-1"
      :style="{ background: toneColor }"
      aria-hidden="true"
    />
    <div class="pl-2">
      <p class="text-xs font-medium text-muted">{{ label }}</p>
      <p class="mt-2 text-2xl font-bold leading-none text-ink">{{ value }}</p>
      <p v-if="hint" class="mt-2 text-xs text-muted">
        <span
          class="mr-1 inline-block h-1.5 w-1.5 rounded-full align-middle"
          :style="{ background: toneBg }"
        />
        {{ hint }}
      </p>
    </div>
  </div>
</template>
