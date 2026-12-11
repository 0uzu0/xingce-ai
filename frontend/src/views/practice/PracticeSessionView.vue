<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NAlert, NButton, NModal, NTag, useMessage } from 'naive-ui'
import { usePracticeSessionStore } from '@/stores/practiceSession'
import type { PracticeSession } from '@/types/api'
import { difficultyLabel } from '@/utils/constants'
import { formatDate, formatDuration, formatPercent } from '@/utils/format'
import PageHeader from '@/components/common/PageHeader.vue'
import DataCard from '@/components/common/DataCard.vue'
import LoadingState from '@/components/common/LoadingState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import ProgressIndicator from '@/components/common/ProgressIndicator.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import AnswerSheet from '@/components/exam/AnswerSheet.vue'
import AnswerOption from '@/components/question/AnswerOption.vue'
import { useAnswerKeyboard } from '@/composables/useAnswerKeyboard'

type OptionState = 'normal' | 'selected' | 'correct' | 'wrong'

interface ScoreSummary {
  answered: number
  correct: number
  accuracy: number
}

const route = useRoute()
const router = useRouter()
const store = usePracticeSessionStore()
const message = useMessage()

const sessionId = Number(route.params.sessionId)

let stopNetwork: (() => void) | null = null
let timer: number | null = null

const elapsed = ref(0)
const invalidId = ref(false)
const showConfirm = ref(false)
const showScore = ref(false)
const retrying = ref(false)
const finishedSession = ref<PracticeSession | null>(null)
let navigated = false

const current = computed(() => store.currentQuestion)

const optionEntries = computed<{ key: string; content: string }[]>(() => {
  const options = current.value?.question?.options ?? {}
  return Object.keys(options)
    .sort()
    .map((key) => ({ key, content: options[key] ?? '' }))
})

const currentMarked = computed<boolean>(() => {
  const id = current.value?.question_id
  return id === undefined ? false : store.isMarked(id)
})

/** AnswerSheet 的 answered/marked 期望「题目下标」，而 store 里存的是 question_id，需要换算。 */
function toIndices(ids: number[]): number[] {
  const idSet = new Set(ids)
  const result: number[] = []
  store.questions.forEach((item, index) => {
    if (idSet.has(item.question_id)) result.push(index)
  })
  return result
}

const answeredIndices = computed<number[]>(() => toIndices(store.answeredIds))
const markedIndices = computed<number[]>(() => toIndices(store.marked))

const graded = computed<boolean>(() => {
  const item = current.value
  if (!item) return false
  return store.isFinished || (item.is_correct !== null && item.is_correct !== undefined)
})

const correctAnswer = computed<string>(() => current.value?.question?.answer ?? '')

const explanation = computed<string>(() => {
  if (!graded.value) return ''
  return current.value?.question?.explanation ?? ''
})

const scoreSummary = computed<ScoreSummary | null>(() => {
  const raw = finishedSession.value?.score_json
  const answered =
    readNumber(raw, ['answered', 'answered_count']) ?? finishedSession.value?.answered_count ?? 0
  const correct =
    readNumber(raw, ['correct', 'correct_count']) ?? finishedSession.value?.correct_count ?? 0
  const accuracy = readNumber(raw, ['accuracy']) ?? (answered > 0 ? correct / answered : 0)
  if (!raw && finishedSession.value?.answered_count === undefined) return null
  return { answered, correct, accuracy }
})

function readNumber(source: Record<string, unknown> | null | undefined, keys: string[]): number | null {
  if (!source) return null
  for (const key of keys) {
    const value = source[key]
    if (typeof value === 'number' && Number.isFinite(value)) return value
    if (typeof value === 'string' && value.trim() !== '' && Number.isFinite(Number(value))) {
      return Number(value)
    }
  }
  return null
}

function optionState(key: string): OptionState {
  const item = current.value
  if (!item) return 'normal'
  const selected = store.answers[item.question_id]?.answer ?? ''
  if (graded.value) {
    if (correctAnswer.value) {
      if (key === correctAnswer.value) return 'correct'
      if (key === selected) return 'wrong'
      return 'normal'
    }
    if (key === selected) {
      if (item.is_correct === true) return 'correct'
      if (item.is_correct === false) return 'wrong'
      return 'selected'
    }
    return 'normal'
  }
  return key === selected ? 'selected' : 'normal'
}

async function choose(key: string): Promise<void> {
  const item = current.value
  if (store.isFinished || !item) return
  await store.selectAnswer(item.question_id, key, elapsed.value)
}

/** 键盘选答：本地立即生效，2s 防抖上报（设计规范 §6）。 */
function chooseByKeyboard(key: string): void {
  const item = current.value
  if (store.isFinished || !item) return
  store.selectAnswerDebounced(item.question_id, key, elapsed.value)
}

async function loadSession(): Promise<void> {
  if (!Number.isFinite(sessionId) || sessionId <= 0) {
    invalidId.value = true
    return
  }
  invalidId.value = false
  await store.load(sessionId, 'practice')
}

async function retryPending(): Promise<void> {
  retrying.value = true
  try {
    const ok = await store.flushPending()
    if (ok > 0) message.success(`已同步 ${ok} 条答案`)
    else if (store.pendingCount > 0) message.warning(store.syncError || '仍有答案未同步，请稍后再试')
    else message.success('所有答案已同步')
  } finally {
    retrying.value = false
  }
}

async function doFinish(): Promise<void> {
  if (store.submitting) return
  const session = await store.finish('manual')
  showConfirm.value = false
  if (!session) {
    message.error(store.syncError || '交卷失败，请重试')
    return
  }
  finishedSession.value = session
  message.success('交卷成功')
  if (session.score_json) {
    showScore.value = true
    return
  }
  await goToPractice()
}

async function goToPractice(): Promise<void> {
  if (navigated) return
  navigated = true
  await router.push({ name: 'practice' })
}

/** 进入解析页：按题查看官方解析、AI 讲解、考点知识卡与同类真题。 */
function goAnalysis(): void {
  const item = current.value
  if (!item) return
  void router.push({
    name: 'practice-analysis',
    params: { sessionId: String(sessionId), recordId: String(item.question_id) },
  })
}

/** 带题进入 AI 助手：qid 用于自动关联题目，q 用于预填提问。 */
function askTutor(): void {
  const item = current.value
  if (!item) return
  void router.push({
    name: 'ai-assistant',
    query: {
      q: `请讲解这道题的解题思路：${(item.question?.stem ?? '').slice(0, 60)}`,
      qid: item.question?.qid ?? '',
    },
  })
}

function closeScore(): void {
  showScore.value = false
  void goToPractice()
}

onMounted(async () => {
  await loadSession()
  stopNetwork = store.bindNetwork()
  const started = store.startedAt ? Date.parse(store.startedAt) : store.serverAdjustedNow
  const used = Number.isFinite(started) ? Math.floor((store.serverAdjustedNow - started) / 1000) : 0
  elapsed.value = Math.max(0, used)
  timer = window.setInterval(() => {
    elapsed.value += 1
    store.tick(1)
    if (store.remainingSeconds === 0 && !store.isFinished && !store.autoFinishTriggered) {
      void store.autoFinish('timeout')
    }
  }, 1000)
  if (store.sessionId) {
    localStorage.setItem(
      'xingce:last-session',
      JSON.stringify({ id: sessionId, at: new Date().toISOString() }),
    )
  }
})

useAnswerKeyboard({
  optionKeys: () => optionEntries.value.map((item) => item.key),
  select: chooseByKeyboard,
  next: () => store.next(),
  prev: () => store.prev(),
  toggleMark: () => store.toggleMark(),
  disabled: () => store.isFinished || store.status !== 'active',
})

onBeforeUnmount(() => {
  stopNetwork?.()
  if (timer) window.clearInterval(timer)
  // 切题/交卷/卸载均 flushPending，避免防抖答案丢失。
  void store.flushPending()
})
</script>

<template>
  <div class="min-w-0">
    <PageHeader title="专项练习">
      <template #extra>
        <span class="text-xs text-muted">会话 #{{ sessionId }}</span>
        <span class="text-xs text-muted">用时 {{ formatDuration(elapsed) }}</span>
        <span v-if="store.deadlineAt" class="text-xs text-muted">截止 {{ formatDate(store.deadlineAt) }}</span>
        <span v-if="store.remainingSeconds !== null" class="text-xs text-muted">剩余 {{ formatDuration(store.remainingSeconds) }}</span>
        <n-tag v-if="store.serverNow" size="small" :bordered="false" type="info">
          服务端校时偏移 {{ Math.round(store.serverOffsetMs / 1000) }}s
        </n-tag>
        <n-tag v-if="store.autoFinishReason" size="small" :bordered="false" type="warning">
          自动交卷原因：{{ store.autoFinishReason }}
        </n-tag>
        <n-tag v-if="store.isFinished" type="success" size="small" :bordered="false">已交卷</n-tag>
      </template>
    </PageHeader>

    <error-state v-if="invalidId" message="无效的练习会话编号" @retry="goToPractice" />
    <loading-state v-else-if="store.status === 'idle' || store.status === 'loading'" message="正在加载练习会话…" />
    <error-state v-else-if="store.status === 'error'" :message="store.error" @retry="loadSession" />
    <empty-state v-else-if="store.total === 0" message="该会话没有题目" />

    <template v-else>
      <div class="mb-4 space-y-2">
        <n-alert v-if="store.online === false" type="warning" :bordered="false">
          网络已断开，答案已暂存本地，恢复后自动同步
        </n-alert>
        <n-alert v-if="store.pendingCount > 0" type="warning" :bordered="false">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <span class="text-sm">
              {{ store.pendingCount }} 条答案待同步<template v-if="store.syncError">：{{ store.syncError }}</template>
            </span>
            <n-button size="tiny" secondary type="warning" :loading="retrying" @click="retryPending">
              立即重试
            </n-button>
          </div>
        </n-alert>
      </div>

      <div class="grid grid-cols-12 gap-4">
        <div class="col-span-12 lg:col-span-3">
          <DataCard>
            <div class="p-3">
              <answer-sheet :total="store.total" :answered="answeredIndices" :marked="markedIndices"
                :current="store.currentIndex" @jump="store.goTo" />
              <div class="mt-3 px-1">
                <progress-indicator :current="store.answeredCount" :total="store.total" label="作答进度" />
              </div>
            </div>
          </DataCard>
        </div>

        <div class="col-span-12 lg:col-span-6">
          <DataCard>
            <div class="p-4 sm:p-5">
              <div class="flex flex-wrap items-center justify-between gap-2">
                <span class="text-sm font-semibold text-ink">
                  第 {{ store.currentIndex + 1 }} / {{ store.total }} 题
                </span>
                <div class="flex flex-wrap items-center gap-1.5">
                  <n-tag v-if="current?.question?.module" size="small" :bordered="false" type="info">
                    {{ current.question.module }}
                  </n-tag>
                  <n-tag v-if="current?.question?.second_level" size="small" :bordered="false">
                    {{ current.question.second_level }}
                  </n-tag>
                  <n-tag v-if="current?.question?.difficulty" size="small" :bordered="false" type="warning">
                    {{ difficultyLabel(current.question.difficulty) }}
                  </n-tag>
                  <n-tag v-if="currentMarked" size="small" :bordered="false" type="error">已标记</n-tag>
                </div>
              </div>

              <p class="mt-4 whitespace-pre-line text-base leading-relaxed text-ink">
                {{ current?.question?.stem || '（题目内容缺失）' }}
              </p>

              <div class="mt-4 space-y-2.5">
                <answer-option v-for="option in optionEntries" :key="option.key" :option-key="option.key"
                  :content="option.content" :state="optionState(option.key)" :disabled="store.isFinished"
                  @click="choose(option.key)" />
              </div>

              <div v-if="explanation" class="mt-5">
                <n-alert type="success" :bordered="false" title="解析">
                  <p class="whitespace-pre-line text-sm leading-relaxed">{{ explanation }}</p>
                  <p v-if="correctAnswer" class="mt-2 text-xs text-muted">正确答案：{{ correctAnswer }}</p>
                  <div class="mt-3 flex flex-wrap gap-2">
                    <n-button size="small" secondary @click="goAnalysis">查看完整解析</n-button>
                    <n-button size="small" secondary @click="askTutor">问 AI</n-button>
                  </div>
                </n-alert>
              </div>
            </div>
          </DataCard>
        </div>

        <div class="col-span-12 lg:col-span-3">
          <DataCard>
            <div class="space-y-4 p-4">
              <div>
                <p class="text-xs text-muted">已答 / 总数</p>
                <p class="mt-1 text-2xl font-semibold text-ink">
                  {{ store.answeredCount }}
                  <span class="text-sm font-normal text-muted">/ {{ store.total }}</span>
                </p>
              </div>

              <div class="grid grid-cols-2 gap-2">
                <n-button size="small" secondary :disabled="store.currentIndex <= 0" @click="store.prev()">
                  上一题
                </n-button>
                <n-button size="small" secondary :disabled="store.currentIndex >= store.total - 1"
                  @click="store.next()">
                  下一题
                </n-button>
              </div>

              <n-button size="small" block :type="currentMarked ? 'warning' : 'default'" secondary
                :disabled="store.isFinished" @click="store.toggleMark()">
                {{ currentMarked ? '取消标记' : '标记本题' }}
              </n-button>

              <div v-if="!store.isFinished" class="border-t border-border pt-4">
                <n-button type="primary" block :disabled="store.submitting" :loading="store.submitting"
                  @click="showConfirm = true">
                  交卷
                </n-button>
                <p class="mt-2 text-xs leading-relaxed text-muted">交卷后答案不可修改，可查看解析。</p>
              </div>
              <p v-else class="border-t border-border pt-4 text-xs leading-relaxed text-muted">
                本次练习已交卷，页面为只读状态，可翻页查看解析。
              </p>
            </div>
          </DataCard>
        </div>
      </div>
    </template>

    <confirm-dialog :show="showConfirm" title="确认交卷" content="交卷后不可修改答案"
      :loading="store.submitting" @confirm="doFinish" @cancel="showConfirm = false" />

    <n-modal v-model:show="showScore" preset="card" title="练习结果" class="w-[min(460px,92vw)]"
      :mask-closable="false" @after-leave="goToPractice">
      <div v-if="scoreSummary" class="grid grid-cols-3 gap-2 text-center">
        <div class="rounded border border-border bg-slate-50 px-2 py-3">
          <p class="text-xs text-muted">已答</p>
          <p class="mt-1 text-lg font-semibold text-ink">{{ scoreSummary.answered }}</p>
        </div>
        <div class="rounded border border-border bg-slate-50 px-2 py-3">
          <p class="text-xs text-muted">正确</p>
          <p class="mt-1 text-lg font-semibold text-success">{{ scoreSummary.correct }}</p>
        </div>
        <div class="rounded border border-border bg-slate-50 px-2 py-3">
          <p class="text-xs text-muted">正确率</p>
          <p class="mt-1 text-lg font-semibold text-brand">{{ formatPercent(scoreSummary.accuracy) }}</p>
        </div>
      </div>
      <p v-if="finishedSession?.finished_at" class="mt-3 text-xs text-muted">
        交卷时间：{{ formatDate(finishedSession.finished_at) }}
      </p>
      <template #footer>
        <div class="flex justify-end">
          <n-button type="primary" @click="closeScore">返回练习首页</n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>
