<script setup lang="ts">
import { computed } from 'vue'
import { NCollapse, NCollapseItem, NTag } from 'naive-ui'
import type { Question } from '@/types/api'
import AnswerOption from '@/components/question/AnswerOption.vue'

type OptionState = 'normal' | 'selected' | 'correct' | 'wrong'

const props = withDefaults(
  defineProps<{
    question: Question
    index?: number
    showAnswer?: boolean
    selected?: string
  }>(),
  { index: undefined, showAnswer: false, selected: '' },
)

const emit = defineEmits<{ (e: 'select', optionKey: string): void }>()

const optionEntries = computed(() =>
  Object.keys(props.question.options)
    .sort()
    .map((key) => ({ key, content: props.question.options[key] ?? '' })),
)

const images = computed(() => props.question.images ?? [])

function optionState(key: string): OptionState {
  if (props.showAnswer) {
    const answer = props.question.answer ?? ''
    if (answer && key === answer) return 'correct'
    if (props.selected && key === props.selected && key !== answer) return 'wrong'
    return 'normal'
  }
  return props.selected && key === props.selected ? 'selected' : 'normal'
}
</script>

<template>
  <article class="rounded-lg border border-border bg-card p-5 shadow-card sm:p-6">
    <div class="mb-3 flex items-start gap-3">
      <span
        v-if="index !== undefined"
        class="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-bold text-white"
        :style="{ background: 'var(--color-primary)' }"
      >
        {{ index + 1 }}
      </span>
      <div class="min-w-0 flex-1">
        <div v-if="question.module || question.difficulty" class="mb-2 flex flex-wrap gap-1.5">
          <NTag v-if="question.module" size="small" :bordered="false" round>{{ question.module }}</NTag>
          <NTag v-if="question.difficulty" size="small" :bordered="false" round type="warning">
            {{ question.difficulty }}
          </NTag>
        </div>
        <p class="whitespace-pre-line break-words text-sm font-medium leading-relaxed text-ink sm:text-base">
          {{ question.stem }}
        </p>
      </div>
    </div>

    <n-collapse v-if="question.material" class="mb-4">
      <n-collapse-item title="查看材料" name="material">
        <p class="whitespace-pre-line break-words text-sm leading-relaxed text-muted">
          {{ question.material }}
        </p>
      </n-collapse-item>
    </n-collapse>

    <div v-if="images.length > 0" class="mb-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
      <img
        v-for="(src, i) in images"
        :key="i"
        :src="src"
        :alt="`题目图片 ${i + 1}`"
        class="max-h-64 w-full rounded-sm border border-border object-contain"
        loading="lazy"
      />
    </div>

    <div class="flex flex-col gap-2.5">
      <AnswerOption
        v-for="opt in optionEntries"
        :key="opt.key"
        :option-key="opt.key"
        :content="opt.content"
        :state="optionState(opt.key)"
        :disabled="showAnswer"
        @click="emit('select', opt.key)"
      />
    </div>

    <div v-if="showAnswer && (question.answer || question.explanation)" class="mt-4 rounded-sm border border-border bg-[#F8FAFC] p-4">
      <p v-if="question.answer" class="text-sm font-semibold" style="color: var(--color-success)">
        正确答案：{{ question.answer }}
      </p>
      <p v-if="question.explanation" class="mt-2 whitespace-pre-line break-words text-sm leading-relaxed text-muted">
        {{ question.explanation }}
      </p>
    </div>
  </article>
</template>
