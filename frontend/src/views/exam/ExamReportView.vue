<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NAlert, NButton, NProgress, NSwitch, NTag, useMessage } from 'naive-ui'
import * as examsApi from '@/api/exams'
import * as practiceApi from '@/api/practice'
import { api, ApiError } from '@/api'
import type { ExamReport, ExamReportItem } from '@/types/api'
import { formatDate, formatPercent } from '@/utils/format'
import PageHeader from '@/components/common/PageHeader.vue'
import DataCard from '@/components/common/DataCard.vue'
import StatCard from '@/components/common/StatCard.vue'
import LoadingState from '@/components/common/LoadingState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import ModuleBarChart from '@/components/charts/ModuleBarChart.vue'
import WeakPointChart from '@/components/charts/WeakPointChart.vue'

interface ModulePoint {
  module: string
  accuracy: number
  answered: number
}

interface WeakPoint {
  name: string
  accuracy: number
  count: number
}

interface DetailRow {
  key: number
  index: number
  questionId: number | null
  stem: string
  myAnswer: string
  correctAnswer: string
  isCorrect: boolean
  explanation: string
  module: string
  secondLevel: string
}

const route = useRoute()
const router = useRouter()
const message = useMessage()

const examId = Number(route.params.id)

const loading = ref(true)
const error = ref('')
const report = ref<ExamReport | null>(null)
const finishedAt = ref<string | null>(null)
const onlyWrong = ref(false)
const addingWrong = ref(false)
const expanded = ref<Set<number>>(new Set())

/** 会话详情里的题目携带 module / second_level，用于图表聚合（报告接口不返回这两个字段）。 */
const questionMeta = ref<Map<number, { module: string; secondLevel: string }>>(new Map())

function readString(value: unknown): string {
  if (typeof value === 'string') return value
  if (typeof value === 'number' || typeof value === 'boolean') return String(value)
  return ''
}

function readNumber(value: unknown): number | null {
  if (typeof value === 'number' && Number.isFinite(value)) return value
  if (typeof value === 'string' && value.trim() !== '' && Number.isFinite(Number(value))) {
    return Number(value)
  }
  return null
}

const total = computed<number>(() => report.value?.total ?? 0)
const answered = computed<number>(() => report.value?.answered ?? 0)
const correct = computed<number>(() => report.value?.correct ?? 0)
const accuracy = computed<number>(() => report.value?.accuracy ?? 0)
const percent = computed<number>(() => Math.round(accuracy.value * 100))

const rows = computed<DetailRow[]>(() => {
  const items = report.value?.items ?? []
  return items.map((item: ExamReportItem, index: number) => {
    const questionId = readNumber(item.question_id)
    const meta = questionId !== null ? questionMeta.value.get(questionId) : undefined
    const stem = readString(item.stem)
    return {
      key: index,
      index: index + 1,
      questionId,
      stem,
      myAnswer: readString(item.answer) || '未作答',
      correctAnswer: readString(item.correct_answer) || '—',
      isCorrect: item.is_correct === true,
      explanation: readString(item.explanation) || '暂无解析',
      module: readString(item.module) || meta?.module || '',
      secondLevel: readString(item.second_level) || meta?.secondLevel || '',
    }
  })
})

const visibleRows = computed<DetailRow[]>(() =>
  onlyWrong.value ? rows.value.filter((row) => !row.isCorrect) : rows.value,
)

const wrongRows = computed<DetailRow[]>(() => rows.value.filter((row) => !row.isCorrect))

/** 模块维度：answered=已答题数，accuracy=正确率。 */
const modulePoints = computed<ModulePoint[]>(() => {
  const buckets = new Map<string, { answered: number; correct: number }>()
  for (const row of rows.value) {
    const name = row.module || '未分类模块'
    const bucket = buckets.get(name) ?? { answered: 0, correct: 0 }
    if (row.myAnswer !== '未作答') bucket.answered += 1
    if (row.isCorrect) bucket.correct += 1
    buckets.set(name, bucket)
  }
  return [...buckets.entries()].map(([module, bucket]) => ({
    module,
    answered: bucket.answered,
    accuracy: bucket.answered > 0 ? bucket.correct / bucket.answered : 0,
  }))
})

/** 考点维度：count=错题数，accuracy=正确率。 */
const weakPoints = computed<WeakPoint[]>(() => {
  const buckets = new Map<string, { answered: number; correct: number; wrong: number }>()
  for (const row of rows.value) {
    const name = row.secondLevel || '未分类考点'
    const bucket = buckets.get(name) ?? { answered: 0, correct: 0, wrong: 0 }
    if (row.myAnswer !== '未作答') bucket.answered += 1
    if (row.isCorrect) bucket.correct += 1
    else bucket.wrong += 1
    buckets.set(name, bucket)
  }
  return [...buckets.entries()].map(([name, bucket]) => ({
    name,
    count: bucket.wrong,
    accuracy: bucket.answered > 0 ? bucket.correct / bucket.answered : 0,
  }))
})

function toggleExpand(key: number): void {
  const next = new Set(expanded.value)
  if (next.has(key)) next.delete(key)
  else next.add(key)
  expanded.value = next
}

function isExpanded(key: number): boolean {
  return expanded.value.has(key)
}

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    if (!Number.isFinite(examId) || examId <= 0) {
      error.value = '无效的考试编号'
      return
    }
    report.value = await examsApi.report(examId)
    try {
      const session = await practiceApi.get(examId)
      finishedAt.value = session.finished_at ?? null
      const map = new Map<number, { module: string; secondLevel: string }>()
      for (const item of session.questions ?? []) {
        map.set(item.question_id, {
          module: item.question?.module ?? '',
          secondLevel: item.question?.second_level ?? '',
        })
      }
      questionMeta.value = map
    } catch {
      // 取不到会话信息时静默降级，报告主体仍可展示
      finishedAt.value = null
    }
  } catch (err) {
    error.value = err instanceof ApiError ? err.message : '加载考试报告失败'
    report.value = null
  } finally {
    loading.value = false
  }
}

async function addWrongToBook(): Promise<void> {
  if (addingWrong.value) return
  const targets = wrongRows.value.filter((row) => row.questionId !== null)
  if (targets.length === 0) {
    message.warning('本次考试没有错题')
    return
  }
  addingWrong.value = true
  try {
    const results = await Promise.allSettled(
      targets.map((row) =>
        api.post('/wrong-questions', { question_id: row.questionId, reason: 'exam' }),
      ),
    )
    const ok = results.filter((item) => item.status === 'fulfilled').length
    const failed = results.length - ok
    if (failed === 0) message.success(`已将 ${ok} 道错题加入错题本`)
    else if (ok === 0) message.error(`加入错题本失败（${failed} 条）`)
    else message.warning(`已加入 ${ok} 条，失败 ${failed} 条`)
  } finally {
    addingWrong.value = false
  }
}

function goConfig(): void {
  void router.push({ name: 'exam-config' })
}

function goDashboard(): void {
  void router.push({ name: 'dashboard' })
}

onMounted(load)
</script>

<template>
  <div class="min-w-0">
    <PageHeader title="考试报告" :subtitle="`考试 #${examId}`">
      <template #extra>
        <span v-if="finishedAt" class="text-xs text-muted">交卷时间：{{ formatDate(finishedAt) }}</span>
        <n-button size="small" secondary @click="goConfig">再考一次</n-button>
        <n-button size="small" secondary @click="goDashboard">返回首页</n-button>
      </template>
    </PageHeader>

    <loading-state v-if="loading" message="正在加载考试报告…" />
    <error-state v-else-if="error" :message="error" @retry="load" />
    <empty-state v-else-if="total === 0" message="该场考试没有题目记录" />

    <template v-else>
      <DataCard class="mb-4">
        <div class="flex flex-wrap items-center gap-6 p-5">
          <n-progress
            type="circle"
            :percentage="percent"
            :stroke-width="10"
            indicator-placement="inside"
            style="width: 120px"
          >
            <div class="text-center">
              <p class="text-2xl font-bold text-ink">{{ percent }}%</p>
              <p class="text-xs text-muted">正确率</p>
            </div>
          </n-progress>
          <div class="grid min-w-0 flex-1 grid-cols-2 gap-3 lg:grid-cols-4">
            <stat-card label="总题数" :value="total" />
            <stat-card label="已答" :value="answered" tone="warning" />
            <stat-card label="正确" :value="correct" tone="success" />
            <stat-card label="正确率" :value="formatPercent(accuracy)" tone="primary" />
          </div>
        </div>
      </DataCard>

      <div class="grid grid-cols-12 gap-4">
        <div class="col-span-12 lg:col-span-6">
          <DataCard class="min-w-0 p-5">
            <h2 class="mb-3 text-base font-bold text-ink">各模块正确率</h2>
            <ModuleBarChart :data="modulePoints" />
          </DataCard>
        </div>
        <div class="col-span-12 lg:col-span-6">
          <DataCard class="min-w-0 p-5">
            <h2 class="mb-3 text-base font-bold text-ink">考点薄弱分布</h2>
            <WeakPointChart :data="weakPoints" />
          </DataCard>
        </div>
      </div>

      <DataCard class="mt-4 min-w-0 p-5">
        <div class="mb-4 flex flex-wrap items-center justify-between gap-3">
          <h2 class="text-base font-bold text-ink">逐题明细</h2>
          <div class="flex flex-wrap items-center gap-3">
            <label class="flex items-center gap-2 text-sm text-muted">
              只看错题
              <n-switch v-model:value="onlyWrong" size="small" />
            </label>
            <n-button
              size="small"
              secondary
              type="warning"
              :loading="addingWrong"
              :disabled="addingWrong || wrongRows.length === 0"
              @click="addWrongToBook"
            >
              错题加入错题本
            </n-button>
          </div>
        </div>

        <n-alert v-if="wrongRows.length === 0" type="success" :bordered="false" class="mb-3">
          本场考试全部答对，没有错题需要整理
        </n-alert>

        <ul class="space-y-2.5">
          <li
            v-for="row in visibleRows"
            :key="row.key"
            class="rounded-sm border border-border bg-card p-3.5"
          >
            <div class="flex flex-wrap items-start justify-between gap-2">
              <div class="min-w-0 flex-1">
                <p class="text-xs text-muted">第 {{ row.index }} 题</p>
                <p class="mt-1 break-words text-sm leading-relaxed text-ink">
                  {{ row.stem.length > 60 ? `${row.stem.slice(0, 60)}…` : row.stem || '（题目内容缺失）' }}
                </p>
              </div>
              <n-tag size="small" :bordered="false" :type="row.isCorrect ? 'success' : 'error'">
                {{ row.isCorrect ? '正确' : '错误' }}
              </n-tag>
            </div>

            <div class="mt-2.5 flex flex-wrap gap-x-6 gap-y-1 text-xs">
              <span class="text-muted">你的答案：<span class="font-medium text-ink">{{ row.myAnswer }}</span></span>
              <span class="text-muted">
                正确答案：<span class="font-medium text-ink">{{ row.correctAnswer }}</span>
              </span>
            </div>

            <n-button size="tiny" quaternary class="mt-2" @click="toggleExpand(row.key)">
              {{ isExpanded(row.key) ? '收起解析' : '展开解析' }}
            </n-button>

            <div v-if="isExpanded(row.key)" class="mt-2 rounded-sm bg-slate-50 p-3">
              <p class="whitespace-pre-line break-words text-xs leading-relaxed text-muted">
                {{ row.explanation }}
              </p>
            </div>
          </li>
        </ul>

        <p v-if="visibleRows.length === 0" class="mt-3 text-sm text-muted">没有符合条件的题目</p>
      </DataCard>
    </template>
  </div>
</template>
