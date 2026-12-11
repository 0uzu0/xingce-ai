<script setup lang="ts">
defineProps<{ title: string; subtitle?: string }>()
</script>

<template>
  <div class="mb-5 flex flex-wrap items-end justify-between gap-3">
    <div class="min-w-0">
      <h1 class="truncate text-xl font-bold text-ink sm:text-2xl">{{ title }}</h1>
      <p v-if="subtitle" class="mt-1.5 break-words text-sm text-muted">{{ subtitle }}</p>
    </div>
    <div class="flex shrink-0 items-center gap-2">
      <slot name="extra" />
    </div>
  </div>
</template>
