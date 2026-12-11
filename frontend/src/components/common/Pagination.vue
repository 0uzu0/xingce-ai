<script setup lang="ts">
import { NPagination } from 'naive-ui'

const props = defineProps<{
  page: number
  pageSize: number
  total: number
}>()

const emit = defineEmits<{
  (e: 'update:page', value: number): void
  (e: 'update:page-size', value: number): void
}>()

function onPage(value: number) {
  emit('update:page', value)
}

function onPageSize(value: number) {
  emit('update:page-size', value)
}
</script>

<template>
  <div class="flex justify-center py-4">
    <n-pagination
      :page="page"
      :page-size="pageSize"
      :item-count="total"
      show-size-picker
      :page-sizes="[20, 50, 100]"
      @update:page="onPage"
      @update:page-size="onPageSize"
    />
  </div>
</template>
