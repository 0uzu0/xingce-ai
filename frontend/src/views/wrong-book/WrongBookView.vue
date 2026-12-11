<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NButton, NInput, NModal, NSelect, NSwitch, NTag, useMessage } from 'naive-ui'
import * as dashboardApi from '@/api/dashboard'
import * as questionsApi from '@/api/questions'
import * as practiceApi from '@/api/practice'
import { ApiError } from '@/api'
import PageHeader from '@/components/common/PageHeader.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import LoadingState from '@/components/common/LoadingState.vue'
import { formatDate } from '@/utils/format'
import type { Question, WrongQuestion, WrongQuestionReview } from '@/types/api'

type CountRange = 'all' | '1' | '2-3' | '4+'
type SortMode = 'count' | 'recent'

interface ReviewItem {
  qid: string | null
  label: string
}

const router = useRouter()
const route = useRoute()
const message = useMessage()

interface Filters {
  includeResolved: boolean
  moduleFilter: string
  countRange: CountRange
  sortMode: SortMode
}

const DEFAULTS: Filters = {
  includeResolved: false,
  moduleFilter: '',
  countRange: 'all',
  sortMode: 'count',
}

const loading = ref(true)
const error = ref('')
const wrongs = ref<WrongQuestion[]>([])
const includeResolved = ref(DEFAULTS.includeResolved)
const moduleByQid = ref<Map<string, string>>(new Map())

const moduleFilter = ref(DEFAULTS.moduleFilter)
const countRange = ref<CountRange>(DEFAULTS.countRange)
const sortMode = ref<SortMode>(DEFAULTS.sortMode)

const queue = ref<unknown[]>([])
const queueLoading = ref(false)
const reviewStarting = ref(false)

const detailOpen = ref(false)
const detailRow = ref<WrongQuestion | null>(null)
const detailQuestion = ref<Question | null>(null)
const detailLoading = ref(false)
const detailError = ref('')
const markingId = ref<number | null>(null)

const reviewOpen = ref(false)
const reviewTarget = ref<WrongQuestion | null>(null)
const reviewCorrect = ref(true)
const reviewWrongAgain = ref(false)
const reviewReason = ref('')
const reviewNote = ref('')
const submittingReview = ref(false)

const countOptions: { label: string; value: CountRange }[] = [
  { label: '全部次数', value: 'all' },
  { label: '1 次', value: '1' },
  { label: '2–3 次', value: '2-3' },
  { label: '4 次及以上', value: '4+' },
]

const sortOptions: { label: string; value: SortMode }[] = [
  { label: '错误次数优先', value: 'count' },
  { label: '最近出错优先', value: 'recent' },
]

function syncQuery(): void {
  const next: Record<string, string> = {}
  if (includeResolved.value !== DEFAULTS.includeResolved) next.resolved = '1'
  if (moduleFilter.value) next.module = moduleFilter.value
  if (countRange.value !== DEFAULTS.countRange) next.count = countRange.value
  if (sortMode.value !== DEFAULTS.sortMode) next.sort = sortMode.value
  const current = JSON.stringify(
    Object.fromEntries(Object.entries(route.query).map(([key, value]) => [key, String(value)])),
  )
  if (JSON.stringify(next) !== current) void router.replace({ query: next })
}

function isCountRange(value: string): value is CountRange {
  return countOptions.some((item) => item.value === value)
}

function isSortMode(value: string): value is SortMode {
  return sortOptions.some((item) => item.value === value)
}

function readQuery(): void {
  const source = route.query
  const text = (key: string): string => (typeof source[key] === 'string' ? String(source[key]) : '')
  const rawCount = text('count')
  const rawSort = text('sort')
  includeResolved.value = text('resolved') === '1'
  moduleFilter.value = text('module')
  countRange.value = isCountRange(rawCount) ? rawCount : DEFAULTS.countRange
  sortMode.value = isSortMode(rawSort) ? rawSort : DEFAULTS.sortMode
}

readQuery()

const moduleOptions = computed<{ label: string; value: string }[]>(() => {
  const modules = new Set<string>()
  for (const wrong of wrongs.value) {
    const qid = wrong.qid ?? ''
    const module = moduleByQid.value.get(qid)
    if (module) modules.add(module)
  }
  return [
    { label: '全部模块', value: '' },
    ...Array.from(modules)
      .sort((a, b) => a.localeCompare(b, 'zh-CN'))
      .map((module) => ({ label: module, value: module })),
  ]
})

function inCountRange(count: number): boolean {
  switch (countRange.value) {
    case '1':
      return count === 1
    case '2-3':
      return count >= 2 && count <= 3
    case '4+':
      return count >= 4
    default:
      return true
  }
}

const visibleWrongs = computed<WrongQuestion[]>(() => {
  const filtered = wrongs.value.filter((wrong) => {
    if (!inCountRange(wrong.wrong_count)) return false
    if (moduleFilter.value !== '') {
      return moduleByQid.value.get(wrong.qid ?? '') === moduleFilter.value
    }
    return true
  })
  return [...filtered].sort((a, b) => {
    if (sortMode.value === 'count') return b.wrong_count - a.wrong_count
    return (b.last_wrong_at ?? '').localeCompare(a.last_wrong_at ?? '')
  })
})

const reviewItems = computed<ReviewItem[]>(() =>
  queue.value.map((raw): ReviewItem => {
    if (raw !== null && typeof raw === 'object') {
      const record = raw as Record<string, unknown>
      const qid = typeof record.qid === 'string' ? record.qid : null
      const stem = typeof record.stem === 'string' ? record.stem : null
      return { qid, label: stem ?? (qid !== null ? `题号 ${qid}` : '复习题目') }
    }
    return { qid: null, label: String(raw) }
  }),
)

const unresolvedCount = computed<number>(() => wrongs.value.filter((wrong) => !wrong.resolved).length)

const detailOptions = computed<{ key: string; value: string }[]>(() => {
  const options = detailQuestion.value?.options ?? {}
  return Object.keys(options).sort().map((key) => ({ key, value: options[key] ?? '' }))
})

function masteryLabel(wrong: WrongQuestion): string {
  const status = (wrong.mastery_status || '').toLowerCase()
  if (status === 'mastered' || status === 'resolved') return '已掌握'
  if (status === 'learning' || status === 'reviewing') return '掌握中'
  if (status === 'weak' || status === 'weak_again') return '薄弱'
  return wrong.resolved ? '已掌握' : '待复习'
}

function masteryType(wrong: WrongQuestion): 'success' | 'warning' | 'error' | 'default' {
  const label = masteryLabel(wrong)
  if (label === '已掌握') return 'success'
  if (label === '掌握中') return 'warning'
  if (label === '薄弱') return 'error'
  return 'default'
}

function masteryPercent(wrong: WrongQuestion): number {
  const score = wrong.mastery_score
  if (score == null || !Number.isFinite(Number(score))) return 0
  const value = Number(score)
  return Math.max(0, Math.min(100, Math.round(value <= 1 && value >= 0 ? value * 100 : value)))
}

function reviewHistory(wrong: WrongQuestion): WrongQuestionReview[] {
  const raw = wrong.reviews ?? wrong.review_history ?? []
  return Array.isArray(raw) ? raw : []
}

function outcomeLabel(item: WrongQuestionReview): string {
  if (typeof item.outcome === 'string') return item.outcome
  if (item.correct === true) return '正确'
  if (item.correct === false) return '错误'
  if (item.wrong_again === true) return '再次做错'
  return '已复习'
}

async function loadModules(): Promise<void> {
  const qids = wrongs.value
    .map((wrong) => wrong.qid)
    .filter((qid): qid is string => typeof qid === 'string' && qid.length > 0)
  if (qids.length === 0) {
    moduleByQid.value = new Map()
    return
  }
  try {
    const result = await questionsApi.list({ limit: 200 })
    const map = new Map<string, string>()
    for (const question of result.items) {
      if (question.qid && question.module) map.set(question.qid, question.module)
    }
    moduleByQid.value = map
  } catch {
    moduleByQid.value = new Map()
  }
}

async function loadWrongs(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    wrongs.value = await dashboardApi.wrongQuestions(includeResolved.value)
    await loadModules()
  } catch (err) {
    error.value = err instanceof ApiError ? err.message : '加载错题本失败'
    wrongs.value = []
  } finally {
    loading.value = false
  }
}

async function loadQueue(): Promise<void> {
  queueLoading.value = true
  try {
    queue.value = await dashboardApi.reviewQueue(20)
  } catch {
    queue.value = []
  } finally {
    queueLoading.value = false
  }
}

function onToggleResolved(): void {
  void loadWrongs()
}

async function openDetail(wrong: WrongQuestion): Promise<void> {
  detailRow.value = wrong
  detailOpen.value = true
  detailQuestion.value = null
  detailError.value = ''
  const qid = wrong.qid ?? ''
  if (qid === '') {
    detailError.value = '该错题缺少题号，无法加载题目详情'
    return
  }
  detailLoading.value = true
  try {
    const question = await questionsApi.getFromList(qid)
    if (question === null) detailError.value = '未找到对应题目，可能已被移除'
    else detailQuestion.value = question
  } catch (err) {
    detailError.value = err instanceof ApiError ? err.message : '加载题目详情失败'
  } finally {
    detailLoading.value = false
  }
}

function openReview(wrong: WrongQuestion): void {
  reviewTarget.value = wrong
  reviewOpen.value = true
  reviewCorrect.value = true
  reviewWrongAgain.value = wrong.last_review_outcome === 'wrong_again'
  reviewReason.value = wrong.reason ?? ''
  reviewNote.value = wrong.note ?? ''
}

async function submitReview(): Promise<void> {
  const target = reviewTarget.value
  if (!target || submittingReview.value) return
  submittingReview.value = true
  try {
    const updated = await dashboardApi.submitWrongReview(target.id, {
      correct: reviewCorrect.value,
      reason: reviewReason.value.trim() || null,
      note: reviewNote.value.trim() || null,
      wrong_again: reviewCorrect.value ? false : reviewWrongAgain.value || true,
    })
    if (updated) {
      wrongs.value = wrongs.value.map((item) => (item.id === target.id ? updated : item))
      if (updated.resolved && !includeResolved.value && !reviewCorrect.value) {
        wrongs.value = wrongs.value.filter((item) => item.id !== target.id)
      }
    } else {
      // fallback：服务端未回传错题实体时，本地更新掌握进度，不直接删除。
      wrongs.value = wrongs.value.map((item) =>
        item.id === target.id
          ? {
              ...item,
              reason: reviewReason.value.trim() || item.reason,
              note: reviewNote.value.trim() || item.note,
              last_reviewed_at: new Date().toISOString(),
              last_review_outcome: reviewCorrect.value ? 'correct' : reviewWrongAgain.value ? 'wrong_again' : 'incorrect',
              mastery_status: reviewCorrect.value ? 'learning' : 'weak',
              reviews: [
                ...reviewHistory(item),
                {
                  correct: reviewCorrect.value,
                  reason: reviewReason.value.trim() || null,
                  note: reviewNote.value.trim() || null,
                  wrong_again: reviewCorrect.value ? false : reviewWrongAgain.value || true,
                  reviewed_at: new Date().toISOString(),
                  id: Date.now(),
                },
              ],
            }
          : item,
      )
    }
    reviewOpen.value = false
    message.success(reviewCorrect.value ? '已记录复习：答对，掌握进度已更新' : '已记录复习：仍需巩固')
  } catch (err) {
    message.error(err instanceof ApiError ? err.message : '复习提交失败，请稍后重试')
  } finally {
    submittingReview.value = false
  }
}

async function markReviewed(wrong: WrongQuestion): Promise<void> {
  markingId.value = wrong.id
  try {
    const updated = await dashboardApi.markReviewed(wrong.id, { correct: true, note: '标记已掌握' })
    if (updated) {
      wrongs.value = wrongs.value.map((item) => (item.id === wrong.id ? updated : item))
    } else if (includeResolved.value) {
      wrongs.value = wrongs.value.map((item) =>
        item.id === wrong.id
          ? { ...item, resolved: true, mastery_status: 'mastered', mastery_score: 100 }
          : item,
      )
    } else {
      // 答对不删除，仍保留掌握进度；通过“包含已掌握”可再次查看。
      wrongs.value = wrongs.value.map((item) =>
        item.id === wrong.id
          ? { ...item, resolved: true, mastery_status: 'mastered', mastery_score: 100 }
          : item,
      )
    }
    message.success('已标记为已掌握')
  } catch (err) {
    message.error(err instanceof ApiError ? err.message : '标记失败，请稍后重试')
  } finally {
    markingId.value = null
  }
}

async function startReview(): Promise<void> {
  const qids = reviewItems.value
    .map((item) => item.qid)
    .filter((qid): qid is string => typeof qid === 'string' && qid.length > 0)
  if (qids.length === 0) {
    message.warning('复习队列暂无可练习的题目')
    return
  }
  reviewStarting.value = true
  try {
    const session = await practiceApi.start({ mode: 'wrong', qids, limit: qids.length })
    await router.push({ name: 'practice-session', params: { sessionId: session.id } })
  } catch (err) {
    message.error(err instanceof ApiError ? err.message : '开始复习失败')
  } finally {
    reviewStarting.value = false
  }
}

function goPractice(): void {
  void router.push({ name: 'practice' })
}

watch(
  () => [includeResolved.value, moduleFilter.value, countRange.value, sortMode.value],
  () => {
    syncQuery()
  },
)

onMounted(() => {
  void loadWrongs()
  void loadQueue()
  syncQuery()
})
</script>

<template>
  <div>
    <PageHeader title="错题本" subtitle="展示错误次数、掌握进度与复习轨迹；答对后保留掌握记录">
      <template #extra>
        <div class="flex items-center gap-2 text-xs text-muted">
          <span>包含已掌握</span>
          <NSwitch v-model:value="includeResolved" size="small" @update:value="onToggleResolved" />
        </div>
      </template>
    </PageHeader>

    <div class="grid gap-4 lg:grid-cols-[1fr_20rem]">
      <section class="min-w-0 rounded-lg border border-border bg-card shadow-card">
        <div class="flex flex-wrap items-center gap-2 border-b border-border px-4 py-3">
          <NSelect v-if="moduleOptions.length > 1" v-model:value="moduleFilter" size="small" :options="moduleOptions" class="!w-36" />
          <NSelect v-model:value="countRange" size="small" :options="countOptions" class="!w-32" />
          <NSelect v-model:value="sortMode" size="small" :options="sortOptions" class="!w-36" />
          <span class="text-xs text-muted">待复习 {{ unresolvedCount }} 题 · 共 {{ visibleWrongs.length }} 题</span>
        </div>

        <LoadingState v-if="loading" />
        <ErrorState v-else-if="error" :message="error" @retry="loadWrongs" />
        <div v-else-if="visibleWrongs.length === 0">
          <EmptyState message="暂无错题，继续保持！" />
          <div class="-mt-6 pb-8 text-center">
            <NButton size="small" type="primary" secondary @click="goPractice">去练习</NButton>
          </div>
        </div>

        <div v-else class="overflow-x-auto">
          <table class="w-full min-w-[860px] border-collapse text-sm">
            <thead>
              <tr class="border-b border-border text-left text-xs text-muted">
                <th class="px-4 py-2 font-medium">题号</th>
                <th class="px-4 py-2 font-medium">题干</th>
                <th class="w-24 px-4 py-2 font-medium">错误次数</th>
                <th class="w-36 px-4 py-2 font-medium">掌握进度</th>
                <th class="w-36 px-4 py-2 font-medium">最近出错</th>
                <th class="w-48 px-4 py-2 font-medium">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="wrong in visibleWrongs"
                :key="wrong.id"
                class="border-b border-border/60 align-top last:border-0"
              >
                <td class="px-4 py-3 text-xs text-muted">{{ wrong.qid ?? '—' }}</td>
                <td class="px-4 py-3">
                  <p class="line-clamp-2 break-words text-ink">{{ wrong.stem ?? '（暂无题干）' }}</p>
                  <p v-if="wrong.reason" class="mt-1 line-clamp-1 text-xs text-muted">原因：{{ wrong.reason }}</p>
                  <p v-if="wrong.ai_cause" class="mt-1 line-clamp-1 text-xs text-muted">AI 归因：{{ wrong.ai_cause }}</p>
                  <p v-if="wrong.note" class="mt-1 line-clamp-1 text-xs text-muted">笔记：{{ wrong.note }}</p>
                </td>
                <td class="px-4 py-3">
                  <NTag size="small" :type="wrong.wrong_count >= 4 ? 'error' : wrong.wrong_count >= 2 ? 'warning' : 'default'">
                    {{ wrong.wrong_count }} 次
                  </NTag>
                </td>
                <td class="px-4 py-3">
                  <NTag size="small" :bordered="false" :type="masteryType(wrong)">
                    {{ masteryLabel(wrong) }}
                  </NTag>
                  <div class="mt-1 h-1.5 w-full overflow-hidden rounded bg-muted-bg">
                    <div
                      class="h-full rounded bg-primary transition-all"
                      :style="{ width: `${masteryPercent(wrong)}%` }"
                      :aria-label="`掌握度 ${masteryPercent(wrong)}%`"
                    />
                  </div>
                  <p class="mt-0.5 text-xs text-muted">
                    {{ wrong.mastery_score == null ? '—' : `${masteryPercent(wrong)}%` }}
                    <span v-if="wrong.mastered_at"> · {{ formatDate(wrong.mastered_at) }}</span>
                  </p>
                  <p v-if="wrong.last_review_outcome" class="mt-0.5 text-xs text-muted">
                    上次复习：{{ wrong.last_review_outcome }}
                  </p>
                </td>
                <td class="px-4 py-3 text-xs text-muted">{{ formatDate(wrong.last_wrong_at) || '—' }}</td>
                <td class="px-4 py-3">
                  <div class="flex flex-wrap gap-1.5">
                    <NButton size="tiny" quaternary @click="openDetail(wrong)">查看解析</NButton>
                    <NButton size="tiny" secondary @click="openReview(wrong)">复习提交</NButton>
                    <NButton
                      v-if="!wrong.resolved"
                      size="tiny"
                      type="primary"
                      secondary
                      :loading="markingId === wrong.id"
                      @click="markReviewed(wrong)"
                    >
                      标记已掌握
                    </NButton>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <aside class="h-fit rounded-lg border border-border bg-card p-4 shadow-card">
        <div class="flex items-center justify-between gap-2">
          <h3 class="text-sm font-semibold text-ink">今日复习队列</h3>
          <NTag size="small" :bordered="false">{{ reviewItems.length }}/20</NTag>
        </div>
        <LoadingState v-if="queueLoading" message="加载复习队列…" />
        <EmptyState v-else-if="reviewItems.length === 0" message="复习队列为空" />
        <ul v-else class="mt-2 max-h-[42vh] space-y-1.5 overflow-auto">
          <li
            v-for="(item, index) in reviewItems"
            :key="`${item.qid ?? 'item'}-${index}`"
            class="rounded-sm bg-canvas px-2.5 py-2"
          >
            <span class="block text-xs text-muted">#{{ index + 1 }} {{ item.qid ?? '' }}</span>
            <span class="mt-0.5 line-clamp-2 block text-sm text-ink">{{ item.label }}</span>
          </li>
        </ul>
        <NButton
          class="mt-3"
          block
          size="small"
          type="primary"
          :loading="reviewStarting"
          :disabled="reviewItems.length === 0"
          @click="startReview"
        >
          开始复习
        </NButton>
        <p v-if="reviewItems.length === 0" class="mt-1 text-xs text-muted">队列为空时无法开始复习</p>
      </aside>
    </div>

    <NModal
      v-model:show="detailOpen"
      preset="card"
      title="题目解析"
      style="width: min(92vw, 640px)"
      :bordered="false"
    >
      <div v-if="detailLoading" class="py-6 text-center text-sm text-muted">加载中…</div>
      <div v-else-if="detailError" class="py-6 text-center text-sm text-error">{{ detailError }}</div>
      <div v-else-if="detailQuestion" class="max-h-[70vh] space-y-3 overflow-auto">
        <p class="text-xs text-muted">
          {{ detailQuestion.qid }} · {{ detailQuestion.module ?? '未分类' }}
          <span v-if="detailRow?.wrong_count"> · 错 {{ detailRow.wrong_count }} 次</span>
          <span v-if="detailRow?.question_version_id"> · 题目版本 {{ detailRow.question_version_id }}</span>
        </p>
        <p class="whitespace-pre-line break-words text-sm text-ink">{{ detailQuestion.stem }}</p>
        <ul class="space-y-1">
          <li v-for="option in detailOptions" :key="option.key" class="text-sm text-ink">
            <span class="mr-1 font-semibold">{{ option.key }}.</span>{{ option.value }}
          </li>
        </ul>
        <p class="text-sm">
          <span class="text-muted">正确答案：</span>
          <span class="font-semibold text-success">{{ detailQuestion.answer ?? '—' }}</span>
        </p>
        <div class="rounded-sm bg-canvas p-3">
          <p class="text-xs font-semibold text-muted">解析</p>
          <p class="mt-1 whitespace-pre-line break-words text-sm text-ink">
            {{ detailQuestion.explanation ?? '暂无解析' }}
          </p>
        </div>
        <div v-if="reviewHistory(detailRow!).length" class="rounded-sm bg-canvas p-3">
          <p class="text-xs font-semibold text-muted">复习轨迹</p>
          <ul class="mt-1 space-y-1">
            <li
              v-for="(item, index) in reviewHistory(detailRow!)"
              :key="index"
              class="text-xs text-ink"
            >
              #{{ index + 1 }} {{ outcomeLabel(item) }}
              <span v-if="item.reviewed_at"> · {{ formatDate(item.reviewed_at) }}</span>
              <span v-if="item.reason"> · {{ item.reason }}</span>
              <span v-if="item.note"> · {{ item.note }}</span>
            </li>
          </ul>
        </div>
      </div>
    </NModal>

    <NModal
      v-model:show="reviewOpen"
      preset="card"
      title="复习提交"
      style="width: min(92vw, 520px)"
      :bordered="false"
    >
      <div class="space-y-3">
        <p class="text-sm text-ink">
          {{ reviewTarget?.stem || '（暂无题干）' }}
        </p>
        <div class="flex items-center gap-4">
          <label class="flex items-center gap-2 text-sm text-ink">
            <input v-model="reviewCorrect" type="radio" value="true" class="accent-primary" />
            答对
          </label>
          <label class="flex items-center gap-2 text-sm text-ink">
            <input v-model="reviewCorrect" type="radio" :value="false" class="accent-primary" />
            答错
          </label>
        </div>
        <label v-if="!reviewCorrect" class="flex items-center gap-2 text-sm text-ink">
          <input v-model="reviewWrongAgain" type="checkbox" class="accent-primary" />
          仍标记为再次做错
        </label>
        <div>
          <label class="mb-1 block text-xs text-muted">错因</label>
          <NInput v-model:value="reviewReason" type="textarea" :rows="2" placeholder="记录错因" />
        </div>
        <div>
          <label class="mb-1 block text-xs text-muted">笔记</label>
          <NInput v-model:value="reviewNote" type="textarea" :rows="2" placeholder="记录复习笔记" />
        </div>
        <div class="flex justify-end gap-2">
          <NButton size="small" secondary @click="reviewOpen = false">取消</NButton>
          <NButton size="small" type="primary" :loading="submittingReview" @click="submitReview">提交</NButton>
        </div>
      </div>
    </NModal>
  </div>
</template>
