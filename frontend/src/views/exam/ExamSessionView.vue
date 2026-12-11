<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NAlert, NBadge, NButton, NTag, useMessage } from 'naive-ui'
import { usePracticeSessionStore } from '@/stores/practiceSession'
import { difficultyLabel } from '@/utils/constants'
import { formatDate, formatDuration } from '@/utils/format'
import PageHeader from '@/components/common/PageHeader.vue'
import DataCard from '@/components/common/DataCard.vue'
import LoadingState from '@/components/common/LoadingState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import ProgressIndicator from '@/components/common/ProgressIndicator.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import AnswerSheet from '@/components/exam/AnswerSheet.vue'
import CountdownTimer from '@/components/exam/CountdownTimer.vue'
import AnswerOption from '@/components/question/AnswerOption.vue'
import { useAnswerKeyboard } from '@/composables/useAnswerKeyboard'

type OptionState = 'normal' | 'selected' | 'correct' | 'wrong'

interface RecentExam {
  id: number
  title: string
  createdAt: string
  status: 'running' | 'finished'
}

const RECENT_KEY = 'xingce:recent-exams'
const MAX_RECENT = 5

const route = useRoute()
const router = useRouter()
const store = usePracticeSessionStore()
const message = useMessage()
const examId = Number(route.params.id)

let stopNetwork: (() => void) | null = null
let timer: number | null = null

const elapsed = ref(0)
const invalidId = ref(false)
const showConfirm = ref(false)
const retrying = ref(false)
const autoFinishing = ref(false)
const leaving = ref(false)
let autoFinishTriggered = false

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
const remaining = computed<number>(() => store.serverRemainingSeconds ?? store.remainingSeconds ?? 0)

const clockLabel = computed(() => {
  if (!store.serverNow) return '服务端校时：未提供 server_now'
  const offsetSeconds = Math.round(store.serverOffsetMs / 1000)
  return `服务端校时：${formatDate(store.serverNow) || '未知'}${offsetSeconds ? `（本地偏移 ${offsetSeconds > 0 ? '+' : ''}${offsetSeconds}s）` : '（本地一致）'}`
})

const deadlineLabel = computed(() =>
  store.deadlineAt ? `截止时间：${formatDate(store.deadlineAt)}` : '截止时间由服务端会话提供',
)

const graded = computed<boolean>(() => {
  const item = current.value
  if (!item) return false
  if (store.isFinished) return true
  return item.is_correct !== null && item.is_correct !== undefined
})

const correctAnswer = computed<string>(() => current.value?.question?.answer ?? '')

const selectedAnswer = computed<string>(() => {
  const id = current.value?.question_id
  if (id === undefined) return ''
  return store.answers[id]?.answer ?? ''
})

function optionState(key: string): OptionState {
  const item = current.value
  if (!item) return 'normal'
  const selected = selectedAnswer.value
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

function readRecentTitle(): string {
  try {
    const raw = localStorage.getItem(RECENT_KEY)
    if (!raw) return ''
    const parsed: unknown = JSON.parse(raw)
    if (!Array.isArray(parsed)) return ''
    for (const item of parsed) {
      if (typeof item !== 'object' || item === null) continue
      const record = item as Partial<RecentExam>
      if (record.id === examId && typeof record.title === 'string') return record.title
    }
  } catch {
    // 忽略本地存储异常
  }
  return ''
}

const examTitle = computed<string>(() => readRecentTitle() || `模拟考试 #${examId}`)

function updateRecentStatus(status: 'running' | 'finished'): void {
  try {
    const raw = localStorage.getItem(RECENT_KEY)
    if (!raw) return
    const parsed: unknown = JSON.parse(raw)
    if (!Array.isArray(parsed)) return
    let changed = false
    const next = parsed.map((item) => {
      if (typeof item !== 'object' || item === null) return item
      const record = item as Record<string, unknown>
      if (record.id !== examId) return item
      changed = true
      return { ...record, status }
    })
    if (!changed) return
    localStorage.setItem(RECENT_KEY, JSON.stringify(next.slice(0, MAX_RECENT)))
  } catch {
    // 本地存储不可用时忽略，不影响交卷流程
  }
}

async function loadSession(): Promise<void> {
  if (!Number.isFinite(examId) || examId <= 0) {
    invalidId.value = true
    return
  }
  invalidId.value = false
  await store.load(examId, 'exam')
}

async function retryPending(): Promise<void> {
  if (retrying.value) return
  retrying.value = true
  try {
    const ok = await store.flushPending()
    if (ok > 0) message.success(`已同步 ${ok} 条`)
    else if (store.pendingCount > 0) message.warning(store.syncError || '仍有答案未同步，请稍后再试')
    else message.success('所有答案已同步')
  } finally {
    retrying.value = false
  }
}

async function goReport(): Promise<void> {
  if (leaving.value) return
  leaving.value = true
  await router.replace({ name: 'exam-report', params: { id: examId } })
}

async function doFinish(): Promise<void> {
  if (store.submitting) return
  const session = await store.finish('manual')
  showConfirm.value = false
  if (!session) {
    message.error(store.syncError || '交卷失败，请重试')
    return
  }
  message.success('交卷成功')
  updateRecentStatus('finished')
  await goReport()
}

async function autoFinish(): Promise<void> {
  if (autoFinishTriggered || autoFinishing.value || store.isFinished) return
  autoFinishTriggered = true
  autoFinishing.value = true
  try {
    const session = await store.autoFinish('timeout')
    if (!session) {
      message.error(store.syncError || '时间到，自动交卷失败，请手动交卷')
      return
    }
    message.warning(`考试时间已到，已自动交卷（原因：${store.autoFinishReason || 'timeout'}）`)
    updateRecentStatus('finished')
    await goReport()
  } finally {
    autoFinishing.value = false
  }
}

async function choose(key: string): Promise<void> {
  const item = current.value
  if (!item || store.isFinished || store.submitting) return
  await store.selectAnswer(item.question_id, key, elapsed.value)
}

function chooseByKeyboard(key: string): void {
  const item = current.value
  if (!item || store.isFinished || store.submitting) return
  store.selectAnswerDebounced(item.question_id, key, elapsed.value)
}

onMounted(async () => {
  await loadSession()
  stopNetwork = store.bindNetwork()
  const started = store.startedAt ? Date.parse(store.startedAt) : Date.now()
  const adjusted = store.serverAdjustedNow
  const used = Number.isFinite(started) ? Math.floor((adjusted - started) / 1000) : 0
  elapsed.value = Math.max(0, used)
  if (store.serverRemainingSeconds === null && store.remainingSeconds === null) {
    store.setRemaining(0)
  }
  if (store.isFinished) {
    await goReport()
    return
  }
  timer = window.setInterval(() => {
    elapsed.value += 1
    store.tick(1)
    if (store.remainingSeconds === 0) void autoFinish()
  }, 1000)
})

useAnswerKeyboard({
  optionKeys: () => optionEntries.value.map((item) => item.key),
  select: chooseByKeyboard,
  next: () => store.next(),
  prev: () => store.prev(),
  toggleMark: () => store.toggleMark(),
  disabled: () => store.isFinished || store.submitting || store.status !== 'active',
})

onBeforeUnmount(() => {
  stopNetwork?.()
  if (timer) window.clearInterval(timer)
  void store.flushScheduled()
})
</script>

<template>
  <div class="min-w-0">
    <PageHeader :title="examTitle" subtitle="考试时长与截止时间由服务端会话决定，倒计时结束自动交卷">
      <template #extra>
        <n-tag size="small" :bordered="false" type="info">考试 #{{ examId }}</n-tag>
        <n-badge :value="store.online ? '在线' : '离线'" :type="store.online ? 'success' : 'error'" />
        <n-tag v-if="store.pendingCount > 0" size="small" :bordered="false" type="warning">
          待同步 {{ store.pendingCount }}
        </n-tag>
        <n-tag v-if="store.isFinished" size="small" :bordered="false" type="success">已交卷</n-tag>
      </template>
    </PageHeader>

    <div class="mb-4 flex flex-wrap items-center gap-3 rounded border border-border bg-card px-4 py-3 shadow-card">
      <countdown-timer :remaining-seconds="remaining" />
      <span class="text-sm text-ink">
        已答 <span class="font-semibold">{{ store.answeredCount }}</span> / {{ store.total }}
      </span>
      <span class="text-xs text-muted">已用时 {{ formatDuration(elapsed) }}</span>
      <span class="text-xs text-muted">{{ clockLabel }}</span>
      <span class="text-xs text-muted">{{ deadlineLabel }}</span>
      <n-tag v-if="store.autoFinishReason" size="small" :bordered="false" type="warning">
        自动交卷原因：{{ store.autoFinishReason }}
      </n-tag>
      <n-button
        v-if="store.pendingCount > 0"
        size="tiny"
        secondary
        type="warning"
        :loading="retrying"
        @click="retryPending"
      >
        立即重试
      </n-button>
    </div>

    <error-state v-if="invalidId" message="无效的考试编号" @retry="goReport" />
    <loading-state
      v-else-if="leaving || store.status === 'idle' || store.status === 'loading'"
      message="正在加载考试…"
    />
    <error-state v-else-if="store.status === 'error'" :message="store.error" @retry="loadSession" />
    <empty-state v-else-if="store.total === 0" message="该场考试没有题目" />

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
        <n-alert v-else-if="store.syncError" type="error" :bordered="false">
          {{ store.syncError }}
        </n-alert>
      </div>

      <div class="grid grid-cols-12 gap-4">
        <div class="col-span-12 lg:col-span-3">
          <DataCard>
            <div class="p-3">
              <answer-sheet
                :total="store.total"
                :answered="answeredIndices"
                :marked="markedIndices"
                :current="store.currentIndex"
                @jump="store.goTo"
              />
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
                <answer-option
                  v-for="option in optionEntries"
                  :key="option.key"
                  :option-key="option.key"
                  :content="option.content"
                  :state="optionState(option.key)"
                  :disabled="store.isFinished || store.submitting"
                  @click="choose(option.key)"
                />
              </div>

              <div class="mt-5 flex flex-wrap items-center justify-between gap-2">
                <n-button size="small" secondary @click="store.toggleMark()">
                  {{ currentMarked ? '取消标记' : '标记本题' }}
                </n-button>
                <span class="text-xs text-muted">已用时 {{ formatDuration(elapsed) }}</span>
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
                <n-button size="small" secondary :disabled="store.currentIndex >= store.total - 1" @click="store.next()">
                  下一题
                </n-button>
              </div>

              <n-button
                type="primary"
                block
                :loading="store.submitting || autoFinishing"
                :disabled="store.isFinished || store.submitting || autoFinishing"
                @click="showConfirm = true"
              >
                交卷
              </n-button>

              <p class="text-xs leading-relaxed text-muted">
                交卷后不可修改答案；服务端截止时间到达时自动交卷（finish_token 幂等）。
              </p>
              <p v-if="store.startedAt" class="text-xs text-muted">开始时间：{{ formatDate(store.startedAt) }}</p>
            </div>
          </DataCard>
        </div>
      </div>
    </template>

    <confirm-dialog
      :show="showConfirm"
      title="确认交卷"
      content="交卷后不可修改答案"
      :loading="store.submitting"
      @confirm="doFinish"
      @cancel="showConfirm = false"
    />
  </div>
</template>
