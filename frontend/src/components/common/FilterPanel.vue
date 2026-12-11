<script setup lang="ts">
// Filter area wrapper: `filters` slot on the left, `actions` slot on the right.
</script>

<template>
  <div class="mb-4 rounded border border-border bg-card p-4 shadow-card">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <div class="flex min-w-0 flex-1 flex-wrap items-center gap-3">
        <slot name="filters" />
      </div>
      <div class="flex shrink-0 flex-wrap items-center gap-2">
        <slot name="actions" />
      </div>
    </div>
  </div>
</template>
