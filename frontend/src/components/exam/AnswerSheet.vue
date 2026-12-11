<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{
  total: number
  answered: number[]
  marked: number[]
  current: number
}>()

const emit = defineEmits<{ (e: 'jump', index: number): void }>()

const answeredSet = computed(() => new Set(props.answered))
const markedSet = computed(() => new Set(props.marked))
const indices = computed(() => Array.from({ length: props.total }, (_, i) => i))

function isMarked(index: number): boolean {
  return markedSet.value.has(index)
}

function isAnswered(index: number): boolean {
  return answeredSet.value.has(index)
}

function stateClass(index: number): string {
  const marked = isMarked(index)
  const answered = isAnswered(index)
  const isCurrent = index === props.current
  if (marked) return 'border-warning bg-[#FFFBEB] text-warning ring-2 ring-warning/30'
  if (isCurrent) return 'border-brand bg-brand text-white ring-2 ring-brand/30'
  if (answered) return 'border-brand bg-[#EFF6FF] text-brand'
  return 'border-border bg-card text-muted hover:border-brand/50'
}
</script>

<template>
  <div class="rounded border border-border bg-card p-4 shadow-card">
    <div class="mb-3 flex items-center justify-between gap-2">
      <h3 class="text-sm font-semibold text-ink">答题卡</h3>
      <span class="text-xs text-muted">已答 {{ answered.length }} / {{ total }}</span>
    </div>
    <div class="grid grid-cols-5 gap-2 sm:grid-cols-6 md:grid-cols-5">
      <button
        v-for="i in indices"
        :key="i"
        type="button"
        class="relative flex h-9 w-full items-center justify-center rounded-sm border text-xs font-medium transition-colors"
        :class="stateClass(i)"
        :aria-label="`第 ${i + 1} 题${isMarked(i) ? '，已标记' : ''}${isAnswered(i) ? '，已作答' : ''}`"
        :aria-current="i === current ? 'true' : undefined"
        @click="emit('jump', i)"
      >
        {{ i + 1 }}
        <span
          v-if="isMarked(i)"
          class="absolute -right-1 -top-1 flex h-3.5 w-3.5 items-center justify-center rounded-full bg-warning text-[9px] text-white shadow"
          aria-hidden="true"
        >★</span>
      </button>
    </div>
    <div class="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-muted">
      <span class="flex items-center gap-1.5">
        <span class="h-3 w-3 rounded-sm border border-brand bg-[#EFF6FF]" />已答
      </span>
      <span class="flex items-center gap-1.5">
        <span class="h-3 w-3 rounded-sm border border-border bg-card" />未答
      </span>
      <span class="flex items-center gap-1.5">
        <span class="relative h-3 w-3 rounded-sm border border-warning bg-[#FFFBEB]">
          <span class="absolute -right-1 -top-1 h-1.5 w-1.5 rounded-full bg-warning" />
        </span>★ 标记（含当前题）
      </span>
      <span class="flex items-center gap-1.5">
        <span class="h-3 w-3 rounded-sm border border-brand bg-brand" />当前
      </span>
    </div>
  </div>
</template>
