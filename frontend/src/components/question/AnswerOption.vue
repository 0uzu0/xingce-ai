<script setup lang="ts">
import { computed } from 'vue'

type OptionState = 'normal' | 'selected' | 'correct' | 'wrong'

const props = withDefaults(
  defineProps<{
    optionKey: string
    content: string
    state?: OptionState
    disabled?: boolean
  }>(),
  { state: 'normal' as OptionState, disabled: false },
)

const emit = defineEmits<{ (e: 'click'): void }>()

const badgeClass = computed(() => {
  switch (props.state) {
    case 'correct':
      return 'border-success bg-success text-white'
    case 'wrong':
      return 'border-error bg-error text-white'
    case 'selected':
      return 'border-brand bg-brand text-white'
    default:
      return 'border-border bg-white text-muted'
  }
})

const rootClass = computed(() => {
  switch (props.state) {
    case 'correct':
      return 'border-success bg-[#F0FDF4]'
    case 'wrong':
      return 'border-error bg-[#FEF2F2]'
    case 'selected':
      return 'border-brand bg-[#EFF6FF]'
    default:
      return 'border-border bg-card hover:border-brand/50 hover:bg-slate-50'
  }
})

function onClick() {
  if (!props.disabled) emit('click')
}
</script>

<template>
  <button
    type="button"
    class="flex w-full items-start gap-3 rounded-sm border px-3.5 py-3 text-left transition-colors"
    :class="[rootClass, disabled ? 'cursor-not-allowed opacity-70' : 'cursor-pointer']"
    :disabled="disabled"
    @click="onClick"
  >
    <span
      class="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full border text-xs font-semibold transition-colors"
      :class="badgeClass"
    >
      {{ optionKey }}
    </span>
    <span class="min-w-0 flex-1 break-words text-sm leading-relaxed text-ink">{{ content }}</span>
  </button>
</template>
