<script setup lang="ts">
defineProps<{
  label: string
  value?: string | number
  suffix?: string
  tone?: 'blue' | 'green' | 'slate' | 'amber'
}>()

const toneClasses: Record<string, string> = {
  blue: 'bg-blue-50 text-brand',
  green: 'bg-emerald-50 text-success',
  slate: 'bg-slate-100 text-ink',
  amber: 'bg-amber-50 text-amber-600',
}
</script>

<template>
  <n-card size="small" class="h-full rounded-xl shadow-card">
    <div class="flex items-center gap-3">
      <span class="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl text-lg font-bold" :class="toneClasses[tone || 'blue']">
        {{ label.slice(0, 1) }}
      </span>
      <div class="min-w-0">
        <p class="truncate text-xs text-muted">{{ label }}</p>
        <p class="truncate text-xl font-bold text-ink">
          {{ value ?? '—' }}<span v-if="value !== undefined && suffix" class="ml-1 text-xs font-normal text-muted">{{ suffix }}</span>
        </p>
      </div>
    </div>
  </n-card>
</template>
