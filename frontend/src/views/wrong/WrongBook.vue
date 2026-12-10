<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { NButton, NCard, NTag } from 'naive-ui'
import { api, ApiError } from '@/api'
import PageHeader from '@/components/PageHeader.vue'
import StatePanel from '@/components/StatePanel.vue'

interface WrongItem {
  id: number | string
  stem?: string
  question?: string
  answer?: string
  correct_answer?: string
  subject?: string
  created_at?: string
  review_count?: number
}

const loading = ref(true)
const error = ref('')
const items = ref<WrongItem[]>([])

async function load() {
  loading.value = true
  error.value = ''
  try {
    const result = await api.get<WrongItem[] | { items?: WrongItem[]; data?: WrongItem[] }>('/wrong')
    items.value = Array.isArray(result) ? result : result.items || result.data || []
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '加载错题本失败'
    items.value = []
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="min-w-0">
    <PageHeader label="错题本" description="集中复习答错的题目，查漏补缺。" />
    <n-card class="rounded-xl shadow-card">
      <StatePanel :loading="loading" :error="error" :empty="items.length === 0" empty-description="暂无错题记录">
        <div class="space-y-3">
          <div v-for="item in items" :key="item.id" class="rounded-xl border border-slate-100 bg-white p-4">
            <div class="mb-2 flex flex-wrap items-center gap-2">
              <n-tag v-if="item.subject" size="small" type="warning">{{ item.subject }}</n-tag>
              <span v-if="item.review_count !== undefined" class="text-xs text-muted">复习 {{ item.review_count }} 次</span>
              <span v-if="item.created_at" class="text-xs text-slate-400">{{ item.created_at }}</span>
            </div>
            <p class="break-words text-sm font-medium leading-6 text-ink">{{ item.stem || item.question || '（暂无题干）' }}</p>
            <div v-if="item.answer || item.correct_answer" class="mt-2 flex flex-wrap gap-4 text-xs">
              <span v-if="item.answer" class="text-red-600">你的答案：{{ item.answer }}</span>
              <span v-if="item.correct_answer" class="text-emerald-600">正确答案：{{ item.correct_answer }}</span>
            </div>
          </div>
        </div>
      </StatePanel>
    </n-card>
  </div>
</template>
