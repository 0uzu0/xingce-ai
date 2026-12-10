<script setup lang="ts">
import { NEmpty, NSkeleton, NAlert } from 'naive-ui'

withDefaults(defineProps<{
  loading?: boolean
  error?: string
  empty?: boolean
  emptyDescription?: string
  minHeight?: number
}>(), { minHeight: 180 })
</script>

<template>
  <div class="w-full min-w-0" :style="{ minHeight: `${minHeight}px` }">
    <n-alert v-if="error" type="error" :show-icon="false" class="mb-3">
      {{ error }}
    </n-alert>
    <n-skeleton v-else-if="loading" text :repeat="4" />
    <n-empty v-else-if="empty" :description="emptyDescription || '暂无数据'" class="py-10" />
    <slot v-else />
  </div>
</template>
