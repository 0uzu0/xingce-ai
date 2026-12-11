<script setup lang="ts">
import { NButton } from 'naive-ui'
import { RefreshOutline } from '@vicons/ionicons5'

withDefaults(defineProps<{ message?: string }>(), { message: '加载失败，请稍后重试' })

const emit = defineEmits<{ (e: 'retry'): void }>()
</script>

<template>
  <div class="flex flex-col items-center justify-center gap-3 py-12">
    <p class="text-sm text-error">{{ message }}</p>
    <NButton size="small" secondary type="primary" @click="emit('retry')">
      <template #icon>
        <n-icon :component="RefreshOutline" />
      </template>
      重试
    </NButton>
  </div>
</template>
