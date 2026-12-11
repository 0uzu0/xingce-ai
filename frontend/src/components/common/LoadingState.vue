<script setup lang="ts">
import { NSpin } from 'naive-ui'

withDefaults(defineProps<{ message?: string }>(), { message: '加载中…' })
</script>

<template>
  <div class="flex flex-col items-center justify-center gap-3 py-12 text-muted">
    <n-spin :size="28" />
    <p class="text-sm">{{ message }}</p>
  </div>
</template>
