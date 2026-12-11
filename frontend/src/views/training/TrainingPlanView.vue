<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { NButton, NTag, useMessage } from 'naive-ui'
import * as dashboardApi from '@/api/dashboard'
import { trainingRecommendations } from '@/api/dashboard'
import { MODULES } from '@/utils/constants'
import { formatDate } from '@/utils/format'
import PageHeader from '@/components/common/PageHeader.vue'
import DataCard from '@/components/common/DataCard.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import LoadingState from '@/components/common/LoadingState.vue'
import type { TrainingRecommendation, TrainingRecommendations, UserStats } from '@/types/api'

const router = useRouter()
const message = useMessage()

const loading = ref(true)
const error = ref('')
const data = ref<TrainingRecommendations | null>(null)
const stats = ref<UserStats | null>(null)

const basedOn = computed(() => data.value?.based_on || '真实学习统计')
const insufficient = computed(() => Boolean(data.value?.insufficient_sample))
const sampleSize = computed<number | null>(() => {
  const raw = data.value?.sample_size ?? stats.value?.total_answers ?? stats.value?.answered
  if (raw == null || !Number.isFinite(Number(raw))) return null
  return Number(raw)
})
const minSample = computed<number | null>(() => {
  const raw = data.value?.min_sample
  if (raw == null || !Number.isFinite(Number(raw))) return null
  return Number(raw)
})
const recommendations = computed<TrainingRecommendation[]>(() => {
  const raw = data.value?.recommendations ?? data.value?.weak_points ?? []
  return Array.isArray(raw) ? raw : []
})
const totalWrong = computed<number>(() => {
  const value = stats.value?.open_wrong_questions
  return value == null || !Number.isFinite(Number(value)) ? 0 : Number(value)
})

function label(item: TrainingRecommendation): string {
  return item.point || item.name || item.second_level || item.module || '未命名考点'
}

function accuracyPercent(item: TrainingRecommendation): number | null {
  if (item.accuracy == null || !Number.isFinite(Number(item.accuracy))) return null
  const value = Number(item.accuracy)
  return Math.round(value <= 1 && value >= 0 ? value * 100 : value)
}

function goGenerate(item?: TrainingRecommendation): void {
  const query: Record<string, string> = {}
  if (item?.point || item?.name) query.point = item.point || item.name || ''
  else if (item?.second_level) query.point = item.second_level
  if (item?.module && MODULES.includes(item.module as (typeof MODULES)[number])) query.module = item.module
  void router.push({ name: 'training-generate', query })
}

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const [statsResult, training] = await Promise.all([
      dashboardApi.stats(30).catch(() => null),
      trainingRecommendations(),
    ])
    data.value = training
    stats.value = statsResult
  } catch (err) {
    error.value = err instanceof Error ? err.message : '加载训练计划失败'
    data.value = null
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<template>
  <div>
    <PageHeader title="个性化训练计划" subtitle="基于真实统计数据推荐薄弱考点；样本不足时明确提示">
      <template #extra>
        <n-button size="small" type="primary" @click="goGenerate()">AI 生成练习</n-button>
      </template>
    </PageHeader>

    <loading-state v-if="loading" message="正在分析学习数据…" />
    <error-state v-else-if="error" :message="error" @retry="load" />

    <template v-else>
      <n-alert v-if="insufficient" type="warning" :bordered="false" class="mb-4">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <span class="text-sm">
            {{ data?.message || '样本不足，推荐结果仅供参考' }}
            <template v-if="sampleSize !== null">当前样本 {{ sampleSize }} 题</template>
            <template v-if="minSample !== null">，建议至少 {{ minSample }} 题</template>
          </span>
          <n-button size="tiny" secondary @click="() => router.push({ name: 'practice' })">去做题积累样本</n-button>
        </div>
      </n-alert>

      <div class="mb-4 grid gap-3 sm:grid-cols-3">
        <DataCard>
          <div class="p-4">
            <p class="text-xs text-muted">样本来源</p>
            <p class="mt-1 text-sm font-semibold text-ink">{{ basedOn }}</p>
            <p class="mt-1 text-xs text-muted">
              {{ sampleSize === null ? '未提供样本量' : `样本量 ${sampleSize}` }}
            </p>
          </div>
        </DataCard>
        <DataCard>
          <div class="p-4">
            <p class="text-xs text-muted">正确率</p>
            <p class="mt-1 text-2xl font-semibold text-ink">
              {{ stats?.accuracy == null ? '—' : `${Math.round(Number(stats.accuracy) * 100)}%` }}
            </p>
            <p class="mt-1 text-xs text-muted">{{ stats?.answered ?? stats?.total_answers ?? 0 }} 次作答</p>
          </div>
        </DataCard>
        <DataCard>
          <div class="p-4">
            <p class="text-xs text-muted">待复习错题</p>
            <p class="mt-1 text-2xl font-semibold text-ink">{{ totalWrong }}</p>
            <p class="mt-1 text-xs text-muted">来自真实错题统计</p>
          </div>
        </DataCard>
      </div>

      <DataCard>
        <div class="p-4">
          <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h2 class="text-base font-semibold text-ink">推荐考点</h2>
            <n-tag size="small" :bordered="false" :type="insufficient ? 'warning' : 'success'">
              {{ insufficient ? '样本不足' : '样本充足' }}
            </n-tag>
          </div>
          <empty-state v-if="!recommendations.length" message="暂无推荐，可先积累答题样本或手动生成练习题" />
          <div v-else class="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            <div v-for="(item, index) in recommendations" :key="index" class="rounded-lg border border-border p-3">
              <div class="flex items-start justify-between gap-2">
                <p class="font-semibold text-ink">{{ label(item) }}</p>
                <n-tag v-if="item.priority != null" size="small" :bordered="false" type="warning">
                  优先级 {{ item.priority }}
                </n-tag>
              </div>
              <div class="mt-2 flex flex-wrap gap-2 text-xs text-muted">
                <n-tag v-if="item.module" size="small" :bordered="false" type="info">{{ item.module }}</n-tag>
                <n-tag v-if="item.second_level" size="small" :bordered="false">{{ item.second_level }}</n-tag>
                <span v-if="accuracyPercent(item) !== null">正确率 {{ accuracyPercent(item) }}%</span>
                <span v-if="item.wrong_count != null">错 {{ item.wrong_count }} 次</span>
                <span v-if="item.count != null">作答 {{ item.count }} 次</span>
                <span v-if="item.recommended_count != null">建议 {{ item.recommended_count }} 题</span>
              </div>
              <p v-if="item.reason" class="mt-2 text-xs leading-relaxed text-muted">{{ item.reason }}</p>
              <n-button class="mt-3" size="tiny" secondary type="primary" @click="goGenerate(item)">
                生成此题练习
              </n-button>
            </div>
          </div>
        </div>
      </DataCard>

      <p v-if="stats?.updated_at" class="mt-3 text-xs text-muted">统计更新于 {{ formatDate(typeof stats?.updated_at === 'string' ? stats.updated_at : null) }}</p>
    </template>
  </div>
</template>
