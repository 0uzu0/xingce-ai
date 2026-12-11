<script setup lang="ts">
import { NEmpty } from 'naive-ui'

withDefaults(defineProps<{ message?: string }>(), { message: '暂无数据' })
</script>

<template>
  <div class="flex flex-col items-center justify-center gap-3 py-12 text-muted">
    <n-empty :description="message" />
  </div>
</template>
