<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { NCard, NTag } from 'naive-ui'
import { api, ApiError } from '@/api'
import PageHeader from '@/components/PageHeader.vue'
import StatePanel from '@/components/StatePanel.vue'

interface KnowledgePoint {
  id: number | string
  name?: string
  title?: string
  category?: string
  mastery?: number
}

interface KnowledgeCard {
  id: number | string
  title?: string
  content?: string
  front?: string
  back?: string
  point_id?: number | string
}

const loading = ref(true)
const error = ref('')
const points = ref<KnowledgePoint[]>([])
const cards = ref<KnowledgeCard[]>([])

async function load() {
  loading.value = true
  error.value = ''
  try {
    const [pointResult, cardResult] = await Promise.all([
      api.get<KnowledgePoint[] | { items?: KnowledgePoint[] }>('/knowledge/points'),
      api.get<KnowledgeCard[] | { items?: KnowledgeCard[] }>('/knowledge/cards'),
    ])
    points.value = Array.isArray(pointResult) ? pointResult : pointResult.items || []
    cards.value = Array.isArray(cardResult) ? cardResult : cardResult.items || []
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '加载知识中心失败'
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="min-w-0">
    <PageHeader label="知识中心" description="知识点与记忆卡片，均从服务端读取。" />
    <n-card class="mb-4 rounded-xl shadow-card">
      <StatePanel :loading="loading" :error="error" :empty="points.length === 0" empty-description="暂无知识点">
        <div class="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
          <div v-for="point in points" :key="point.id" class="rounded-xl border border-slate-100 bg-white p-4">
            <div class="flex items-start justify-between gap-2">
              <h3 class="min-w-0 break-words text-sm font-semibold text-ink">{{ point.name || point.title || '未命名知识点' }}</h3>
              <n-tag v-if="point.category" size="small">{{ point.category }}</n-tag>
            </div>
            <p v-if="point.mastery !== undefined" class="mt-2 text-xs text-muted">掌握度：{{ point.mastery }}%</p>
          </div>
        </div>
      </StatePanel>
    </n-card>

    <n-card title="记忆卡片" class="rounded-xl shadow-card">
      <StatePanel :loading="loading" :error="error" :empty="cards.length === 0" empty-description="暂无记忆卡片">
        <div class="grid grid-cols-1 gap-3 md:grid-cols-2">
          <div v-for="card in cards" :key="card.id" class="rounded-xl bg-slate-50 p-4">
            <h4 class="mb-2 break-words text-sm font-semibold text-ink">{{ card.title || card.front || '卡片' }}</h4>
            <p class="break-words text-xs leading-6 text-muted">{{ card.content || card.back || '（暂无内容）' }}</p>
          </div>
        </div>
      </StatePanel>
    </n-card>
  </div>
</template>
