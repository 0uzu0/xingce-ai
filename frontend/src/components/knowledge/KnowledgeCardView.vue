<script setup lang="ts">
import { computed } from 'vue'
import { NTag } from 'naive-ui'
import type { KnowledgeCard } from '@/types/api'

const props = defineProps<{ card: KnowledgeCard }>()

const versionLabel = computed(() => `v${props.card.version}`)

const statusType = computed<'default' | 'success' | 'warning' | 'error'>(() => {
  const status = props.card.status
  if (status === 'published' || status === 'approved') return 'success'
  if (status === 'pending' || status === 'reviewing') return 'warning'
  if (status === 'rejected' || status === 'archived') return 'error'
  return 'default'
})
</script>

<template>
  <article class="flex h-full flex-col rounded-lg border border-border bg-card p-5 shadow-card transition-shadow hover:shadow-md">
    <div class="mb-2 flex items-start justify-between gap-2">
      <h3 class="min-w-0 flex-1 break-words text-base font-bold text-ink">{{ card.title }}</h3>
      <NTag size="small" round :type="statusType">{{ versionLabel }}</NTag>
    </div>
    <p class="min-w-0 flex-1 whitespace-pre-line break-words text-sm leading-relaxed text-muted">
      {{ card.content }}
    </p>
  </article>
</template>
