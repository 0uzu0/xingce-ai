<script setup lang="ts">
import { NIcon } from 'naive-ui'
import { BookOutline } from '@vicons/ionicons5'

defineProps<{ label: string; description?: string; count?: number | string }>()
</script>

<template>
  <div class="mb-5 min-w-0">
    <div class="flex min-w-0 flex-wrap items-center gap-2">
      <span class="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-blue-50 text-brand">
        <n-icon size="19"><BookOutline /></n-icon>
      </span>
      <h1 class="truncate text-xl font-bold text-ink sm:text-2xl">{{ label }}</h1>
      <span v-if="count !== undefined" class="rounded-full bg-slate-100 px-2 py-0.5 text-xs text-muted">{{ count }} 项</span>
    </div>
    <p v-if="description" class="mt-2 break-words text-sm text-muted">{{ description }}</p>
  </div>
</template>
