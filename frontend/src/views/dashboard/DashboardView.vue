<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { NButton, NTag } from 'naive-ui'
import { ApiError } from '@/api'
import * as dashboardApi from '@/api/dashboard'
import * as knowledgeApi from '@/api/knowledge'
import * as questionsApi from '@/api/questions'
import { useUserStore } from '@/stores/user'
import type { HealthInfo, KnowledgeCard, Question, UserStats, WrongQuestion } from '@/types/api'
import PageHeader from '@/components/common/PageHeader.vue'
import StatCard from '@/components/common/StatCard.vue'
import DataCard from '@/components/common/DataCard.vue'
import LoadingState from '@/components/common/LoadingState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import TrendLineChart from '@/components/charts/TrendLineChart.vue'
import ModuleBarChart from '@/components/charts/ModuleBarChart.vue'
import KnowledgeCardView from '@/components/knowledge/KnowledgeCardView.vue'
import { formatDate, formatNumber, formatPercent } from '@/utils/format'

interface ModulePoint {
  module: string
  accuracy: number
  answered: number
}

type ModuleMode = 'accuracy' | 'answered' | 'empty'

const router = useRouter()
const userStore = useUserStore()

const loading = ref(true)

const stats = ref<UserStats | null>(null)
const statsError = ref('')

const wrongList = ref<WrongQuestion[]>([])
const wrongError = ref('')

const cards = ref<KnowledgeCard[]>([])
const cardsError = ref('')

const recentQuestions = ref<Question[]>([])
const recentError = ref('')

const health = ref<HealthInfo | null>(null)
const healthFailed = ref(false)

function errorText(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback
}

/* ---------------- 派生数据 ---------------- */

const todayLabel = computed(() => {
  const now = new Date()
  const week = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'][now.getDay()] ?? ''
  return `${formatDate(now, 'YYYY年MM月DD日')} ${week}`
})

const answeredTotal = computed(() => stats.value?.total_answers ?? stats.value?.answered ?? 0)

const sessionTotal = computed(() => {
  const value = stats.value
  if (!value) return 0
  if (typeof value.total_sessions === 'number') return value.total_sessions
  const legacy = value.sessions
  return typeof legacy === 'number' ? legacy : 0
})

const accuracyLabel = computed(() => formatPercent(stats.value?.accuracy))

const openWrong = computed(() => wrongList.value.filter((item) => !item.resolved))
const openWrongCount = computed(() => openWrong.value.length)
const wrongPreview = computed(() => openWrong.value.slice(0, 5))

const trendData = computed(() => stats.value?.daily ?? [])

/**
 * by_module 兼容两种后端形态：
 * - 契约形态 `{ 模块: 0–1 正确率 }`；
 * - 旧形态 `{ 模块: 答题数 }`。
 * 判定方式：所有值都落在 0–1 视为正确率形态，否则视为答题量形态。
 * 优先使用后端提供的 by_module_detail（同时含题量与正确率）。
 * 缺失的那一维不伪造，只留 0 并在图表下方用说明文字标注。
 */
function readByModule(raw: Record<string, number> | undefined): {
  points: ModulePoint[]
  mode: ModuleMode
} {
  const detail = stats.value?.by_module_detail
  if (Array.isArray(detail) && detail.length > 0) {
    return {
      points: detail.map((item) => ({
        module: item.module,
        accuracy: item.accuracy,
        answered: item.answered,
      })),
      mode: 'accuracy',
    }
  }
  const entries = Object.entries(raw ?? {}).filter(([, value]) => Number.isFinite(value))
  if (entries.length === 0) return { points: [], mode: 'empty' }
  const accuracyShape = entries.every(([, value]) => value >= 0 && value <= 1)
  return {
    points: entries.map(([module, value]) => ({
      module,
      accuracy: accuracyShape ? value : 0,
      answered: accuracyShape ? 0 : Math.round(value),
    })),
    mode: accuracyShape ? 'accuracy' : 'answered',
  }
}

const moduleStats = computed(() => readByModule(stats.value?.by_module))
const modulePoints = computed(() => moduleStats.value.points)
const moduleMode = computed(() => moduleStats.value.mode)

const recommendedCards = computed(() => cards.value.slice(0, 3))

const healthTag = computed<{ text: string; type: 'success' | 'warning' | 'default' }>(() => {
  if (healthFailed.value) return { text: '题库服务状态未知', type: 'warning' }
  const info = health.value
  if (!info) return { text: '正在检查题库服务…', type: 'default' }
  const count = typeof info.questions === 'number' ? info.questions : null
  const ok = info.status === 'ok' || info.status === 'healthy'
  if (!ok) return { text: `题库服务异常（${info.status}）`, type: 'warning' }
  return {
    text: count === null ? '题库服务正常' : `题库可用 · ${formatNumber(count)} 题`,
    type: 'success',
  }
})

/* ---------------- 数据加载 ---------------- */

async function loadStats() {
  statsError.value = ''
  try {
    stats.value = await dashboardApi.stats(30)
  } catch (error) {
    statsError.value = errorText(error, '学习数据加载失败')
  }
}

async function loadWrong() {
  wrongError.value = ''
  try {
    wrongList.value = await dashboardApi.wrongQuestions(false)
  } catch (error) {
    wrongError.value = errorText(error, '错题列表加载失败')
  }
}

async function loadCards() {
  cardsError.value = ''
  try {
    cards.value = await knowledgeApi.listCards()
  } catch (error) {
    cardsError.value = errorText(error, '知识卡片加载失败')
  }
}

async function loadRecentQuestions() {
  recentError.value = ''
  try {
    const result = await questionsApi.list({ limit: 5 })
    recentQuestions.value = result.items
  } catch (error) {
    recentError.value = errorText(error, '题目速览加载失败')
  }
}

async function loadHealth() {
  healthFailed.value = false
  try {
    health.value = await dashboardApi.health()
  } catch {
    health.value = null
    healthFailed.value = true
  }
}

async function loadAll() {
  loading.value = true
  await Promise.allSettled([
    loadStats(),
    loadWrong(),
    loadCards(),
    loadRecentQuestions(),
    loadHealth(),
  ])
  loading.value = false
}

onMounted(loadAll)

/* ---------------- 交互 ---------------- */

function goWrongBook() {
  router.push({ name: 'wrong-book' })
}

function goPractice() {
  router.push({ name: 'practice' })
}

function goQuestionBank() {
  router.push({ name: 'question-bank' })
}

function goKnowledge() {
  router.push({ name: 'knowledge' })
}

function goQuestion(qid: string) {
  router.push({ name: 'question-detail', params: { qid } })
}
</script>

<template>
  <div class="min-w-0">
    <PageHeader
      :title="`你好，${userStore.displayName}`"
      :subtitle="`${todayLabel} · 今日目标：20 题，保持节奏就有进步`"
    >
      <template #extra>
        <NTag size="small" round :type="healthTag.type">{{ healthTag.text }}</NTag>
        <NButton size="small" type="primary" @click="goPractice">开始练习</NButton>
      </template>
    </PageHeader>

    <LoadingState v-if="loading" message="正在加载学习数据…" />

    <template v-else>
      <!-- 四张统计卡 -->
      <div class="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="累计答题"
          :value="statsError ? '--' : formatNumber(answeredTotal)"
          hint="近 30 天口径"
        />
        <StatCard
          label="正确率"
          :value="statsError ? '--' : accuracyLabel"
          tone="success"
          hint="基于已作答题目"
        />
        <StatCard
          label="练习场次"
          :value="statsError ? '--' : formatNumber(sessionTotal)"
          tone="warning"
          hint="练习与模考会话"
        />
        <StatCard
          label="错题待复习"
          :value="wrongError ? '--' : formatNumber(openWrongCount)"
          tone="error"
          hint="未标记已复习的错题"
        />
      </div>

      <!-- 图表两栏 -->
      <div class="mt-5 grid grid-cols-1 gap-5 xl:grid-cols-2">
        <DataCard class="min-w-0 p-5">
          <div class="mb-3 flex items-center justify-between gap-2">
            <h2 class="text-base font-bold text-ink">近 30 天答题趋势</h2>
            <NButton size="tiny" quaternary type="primary" @click="goPractice">去练习</NButton>
          </div>
          <ErrorState v-if="statsError" :message="statsError" @retry="loadStats" />
          <TrendLineChart v-else :data="trendData" />
        </DataCard>

        <DataCard class="min-w-0 p-5">
          <div class="mb-3 flex items-center justify-between gap-2">
            <h2 class="text-base font-bold text-ink">模块正确率</h2>
            <NButton size="tiny" quaternary type="primary" @click="goQuestionBank">去刷题</NButton>
          </div>
          <ErrorState v-if="statsError" :message="statsError" @retry="loadStats" />
          <template v-else>
            <ModuleBarChart :data="modulePoints" />
            <p v-if="moduleMode === 'answered'" class="mt-2 text-xs text-muted">
              当前统计接口只返回各模块答题量，模块正确率待后端补充后展示。
            </p>
            <p v-else-if="moduleMode === 'accuracy'" class="mt-2 text-xs text-muted">
              当前统计接口只返回各模块正确率，模块答题量待后端补充后展示。
            </p>
          </template>
        </DataCard>
      </div>

      <!-- 三栏 -->
      <div class="mt-5 grid grid-cols-1 gap-5 lg:grid-cols-3">
        <!-- 待复习错题 -->
        <DataCard class="min-w-0 p-5">
          <div class="mb-3 flex items-center justify-between gap-2">
            <h2 class="text-base font-bold text-ink">待复习错题</h2>
            <NButton size="tiny" quaternary type="primary" @click="goWrongBook">全部</NButton>
          </div>
          <ErrorState v-if="wrongError" :message="wrongError" @retry="loadWrong" />
          <template v-else>
            <ul v-if="wrongPreview.length > 0" class="space-y-3">
              <li
                v-for="item in wrongPreview"
                :key="item.id"
                class="flex items-start justify-between gap-3 border-b border-border pb-3 last:border-0 last:pb-0"
              >
                <p class="min-w-0 flex-1 text-sm leading-relaxed text-ink line-clamp-2">
                  {{ item.stem || '（题干缺失）' }}
                </p>
                <div class="flex shrink-0 items-center gap-2">
                  <NTag size="tiny" type="error" round>错 {{ item.wrong_count }} 次</NTag>
                  <NButton size="tiny" secondary type="primary" @click="goWrongBook">去复习</NButton>
                </div>
              </li>
            </ul>
            <template v-else>
              <EmptyState message="暂无待复习错题" />
              <div class="flex justify-center">
                <NButton size="small" secondary type="primary" @click="goQuestionBank">去题库刷题</NButton>
              </div>
            </template>
          </template>
        </DataCard>

        <!-- 最近练习场次 -->
        <DataCard class="min-w-0 p-5">
          <h2 class="mb-3 text-base font-bold text-ink">最近练习场次</h2>
          <ErrorState v-if="statsError" :message="statsError" @retry="loadStats" />
          <div v-else-if="sessionTotal > 0" class="space-y-4">
            <div class="rounded-lg bg-brand-light p-4">
              <p class="text-xs text-muted">累计完成</p>
              <p class="mt-1 text-2xl font-bold text-ink">
                {{ formatNumber(sessionTotal) }} <span class="text-sm font-medium text-muted">场</span>
              </p>
              <p class="mt-2 text-xs leading-relaxed text-muted">
                每完成一场练习或模考，统计报告都会自动更新。
              </p>
            </div>
            <div class="flex flex-wrap gap-2">
              <NButton size="small" type="primary" @click="goPractice">继续练习</NButton>
              <NButton size="small" secondary @click="router.push({ name: 'statistics' })">
                查看统计
              </NButton>
            </div>
          </div>
          <template v-else>
            <EmptyState message="还没有练习记录" />
            <div class="flex justify-center">
              <NButton size="small" type="primary" @click="goPractice">开始练习</NButton>
            </div>
          </template>
        </DataCard>

        <!-- 知识卡推荐 -->
        <DataCard class="min-w-0 p-5">
          <div class="mb-3 flex items-center justify-between gap-2">
            <h2 class="text-base font-bold text-ink">今日知识卡</h2>
            <NButton size="tiny" quaternary type="primary" @click="goKnowledge">知识库</NButton>
          </div>
          <ErrorState v-if="cardsError" :message="cardsError" @retry="loadCards" />
          <div v-else-if="recommendedCards.length > 0" class="space-y-3">
            <KnowledgeCardView v-for="card in recommendedCards" :key="card.id" :card="card" />
          </div>
          <template v-else>
            <EmptyState message="知识库还没有卡片" />
            <div class="flex justify-center">
              <NButton size="small" secondary type="primary" @click="goKnowledge">去知识库看看</NButton>
            </div>
          </template>
        </DataCard>
      </div>

      <!-- 题库速览（questionsApi.list 前 5 条） -->
      <DataCard class="mt-5 min-w-0 p-5">
        <div class="mb-3 flex items-center justify-between gap-2">
          <h2 class="text-base font-bold text-ink">题库速览</h2>
          <NButton size="tiny" quaternary type="primary" @click="goQuestionBank">进入题库</NButton>
        </div>
        <ErrorState v-if="recentError" :message="recentError" @retry="loadRecentQuestions" />
        <ul v-else-if="recentQuestions.length > 0" class="space-y-2">
          <li
            v-for="question in recentQuestions"
            :key="question.id"
            class="flex cursor-pointer items-center justify-between gap-3 rounded px-2 py-2 hover:bg-canvas"
            @click="goQuestion(question.qid)"
          >
            <p class="min-w-0 flex-1 truncate text-sm text-ink">{{ question.stem }}</p>
            <NTag v-if="question.module" size="tiny" round>{{ question.module }}</NTag>
          </li>
        </ul>
        <template v-else>
          <EmptyState message="题库暂无题目" />
          <div class="flex justify-center">
            <NButton size="small" secondary type="primary" @click="goQuestionBank">去题库</NButton>
          </div>
        </template>
      </DataCard>
    </template>
  </div>
</template>
