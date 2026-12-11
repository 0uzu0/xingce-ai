<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import { NButton, NIcon } from 'naive-ui'
import { SearchOutline } from '@vicons/ionicons5'

const props = withDefaults(
  defineProps<{
    modelValue: string
    placeholder?: string
    loading?: boolean
  }>(),
  { placeholder: '搜索…', loading: false },
)

const emit = defineEmits<{
  (e: 'update:modelValue', value: string): void
  (e: 'search', value: string): void
}>()

const DEBOUNCE_MS = 300
let timer: ReturnType<typeof setTimeout> | null = null

function onInput(event: Event) {
  const value = (event.target as HTMLInputElement).value
  emit('update:modelValue', value)
}

watch(
  () => props.modelValue,
  (value) => {
    if (timer) clearTimeout(timer)
    timer = setTimeout(() => {
      timer = null
      emit('search', value)
    }, DEBOUNCE_MS)
  },
)

function flush() {
  if (timer) {
    clearTimeout(timer)
    timer = null
  }
  emit('search', props.modelValue)
}

onBeforeUnmount(() => {
  if (timer) clearTimeout(timer)
})
</script>

<template>
  <div class="relative w-full sm:w-72">
    <input
      type="text"
      class="h-9 w-full rounded-sm border border-border bg-card pl-3 pr-16 text-sm text-ink placeholder:text-muted focus:border-brand focus:outline-none focus:ring-2 focus:ring-brand/20"
      :placeholder="placeholder"
      :value="modelValue"
      @input="onInput"
      @keyup.enter="flush"
    />
    <NButton
      class="!absolute right-1 top-1 !h-7 !w-7"
      size="tiny"
      quaternary
      :loading="loading"
      aria-label="搜索"
      @click="flush"
    >
      <template #icon>
        <n-icon :component="SearchOutline" />
      </template>
    </NButton>
  </div>
</template>
