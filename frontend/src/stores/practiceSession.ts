import { defineStore } from 'pinia'
import { watch } from 'vue'
import { ApiError } from '@/api'
import * as practiceApi from '@/api/practice'
import * as examApi from '@/api/exams'
import { useOnlineStatus } from '@/utils/offline'
import type { AnswerResult, FinishRequest, PracticeSession, SessionQuestion } from '@/types/api'

/**
 * 单题本地作答状态。`updatedAt` 是本地单调时间戳，用于：
 * 1. 离线重试时只提交每题最新答案（旧答案直接丢弃）；
 * 2. 与后端 `answered_at` 比较，避免用旧答案覆盖服务端较新的作答。
 */
export interface LocalAnswer {
  questionId: number
  answer: string
  updatedAt: number
  syncedAt: number | null
  syncing: boolean
  error: string | null
  timeSpentSeconds?: number | null
  answerVersion?: number | string | null
  answerSnapshot?: Record<string, unknown> | null
}

export interface PracticeSessionState {
  sessionId: number | null
  mode: 'practice' | 'exam'
  status: 'idle' | 'loading' | 'active' | 'finished' | 'error'
  error: string
  questions: SessionQuestion[]
  currentIndex: number
  answers: Record<number, LocalAnswer>
  marked: number[]
  remainingSeconds: number | null
  startedAt: string | null
  finishedAt: string | null
  submitting: boolean
  online: boolean
  syncError: string
  syncedCount: number
  syncTimers: Record<number, ReturnType<typeof setTimeout>>
  /** 服务端时钟与本地 Date.now() 的偏移，deadline 倒计时以此校正。 */
  serverOffsetMs: number
  serverNow: string | null
  deadlineAt: string | null
  finishToken: string | null
  /** 页面加载或倒计时归零时只触发一次服务端幂等交卷。 */
  autoFinishTriggered: boolean
  autoFinishReason: string | null
  finishResult: PracticeSession | null
}

/** 自动保存防抖窗口（毫秒），对应设计规范 §6「答题数据 2s 防抖上报」。 */
export const AUTOSAVE_DEBOUNCE_MS = 2000

function now(): number {
  return Date.now()
}

function errorText(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback
}

function parseDate(value: string | null | undefined): number | null {
  if (!value) return null
  const stamp = Date.parse(value)
  return Number.isFinite(stamp) ? stamp : null
}

export const usePracticeSessionStore = defineStore('practiceSession', {
  state: (): PracticeSessionState => ({
    sessionId: null,
    mode: 'practice',
    status: 'idle',
    error: '',
    questions: [],
    currentIndex: 0,
    answers: {},
    marked: [],
    remainingSeconds: null,
    startedAt: null,
    finishedAt: null,
    submitting: false,
    online: true,
    syncError: '',
    syncedCount: 0,
    syncTimers: {},
    serverOffsetMs: 0,
    serverNow: null,
    deadlineAt: null,
    finishToken: null,
    autoFinishTriggered: false,
    autoFinishReason: null,
    finishResult: null,
  }),

  getters: {
    currentQuestion(state): SessionQuestion | null {
      return state.questions[state.currentIndex] ?? null
    },
    total(state): number {
      return state.questions.length
    },
    answeredIds(state): number[] {
      return Object.keys(state.answers)
        .map((key) => Number(key))
        .filter((id) => Boolean(state.answers[id]?.answer))
    },
    answeredCount(): number {
      return this.answeredIds.length
    },
    isFinished(state): boolean {
      return state.status === 'finished'
    },
    hasPending(state): boolean {
      return Object.values(state.answers).some(
        (item) => item.answer && (item.syncedAt === null || item.error !== null),
      )
    },
    pendingCount(state): number {
      return Object.values(state.answers).filter(
        (item) => item.answer && (item.syncedAt === null || item.error !== null),
      ).length
    },
    /** 服务端校正后的当前时间（毫秒）。 */
    serverAdjustedNow(state): number {
      return now() + state.serverOffsetMs
    },
    /** 基于 deadline_at - server_now 的剩余秒数。 */
    serverRemainingSeconds(state): number | null {
      const deadline = parseDate(state.deadlineAt)
      if (deadline === null) return state.remainingSeconds
      return Math.max(0, Math.ceil((deadline - this.serverAdjustedNow) / 1000))
    },
  },

  actions: {
    bindNetwork(): () => void {
      const online = useOnlineStatus()
      this.online = online.value
      const stop = watch(online, (value) => {
        this.online = value
        if (value) void this.flushPending()
      })
      return stop
    },

    reset(): void {
      this.cancelScheduled()
      this.sessionId = null
      this.status = 'idle'
      this.error = ''
      this.questions = []
      this.currentIndex = 0
      this.answers = {}
      this.marked = []
      this.remainingSeconds = null
      this.startedAt = null
      this.finishedAt = null
      this.submitting = false
      this.syncError = ''
      this.syncedCount = 0
      this.serverOffsetMs = 0
      this.serverNow = null
      this.deadlineAt = null
      this.finishToken = null
      this.autoFinishTriggered = false
      this.autoFinishReason = null
      this.finishResult = null
    },

    async load(sessionId: number, mode: 'practice' | 'exam' = 'practice'): Promise<boolean> {
      this.reset()
      this.sessionId = sessionId
      this.mode = mode
      this.status = 'loading'
      try {
        const session: PracticeSession = await practiceApi.get(sessionId)
        this.applySession(session)
        this.status = session.status === 'finished' ? 'finished' : 'active'
        return true
      } catch (error) {
        this.error = errorText(error, '加载答题会话失败')
        this.status = 'error'
        return false
      }
    },

    /** 恢复服务端会话快照：答案、标记、用时、版本、服务端时钟、截止时间和进度。 */
    applySession(session: PracticeSession): void {
      this.questions = [...(session.questions ?? [])].sort((a, b) => a.seq - b.seq)
      this.startedAt = session.started_at ?? null
      this.finishedAt = session.finished_at ?? null
      this.serverNow = session.server_now ?? null
      this.deadlineAt = session.deadline_at ?? null
      this.finishToken = session.finish_token ?? null
      this.finishResult = session.status === 'finished' ? session : this.finishResult
      if (session.status === 'finished') {
        this.autoFinishTriggered = true
        this.autoFinishReason = session.finish_reason ?? 'already_finished'
      }

      const serverNowMs = parseDate(session.server_now)
      if (serverNowMs !== null) this.serverOffsetMs = serverNowMs - now()
      const deadlineMs = parseDate(session.deadline_at)
      if (deadlineMs !== null) {
        const base = serverNowMs ?? now() + this.serverOffsetMs
        this.remainingSeconds = Math.max(0, Math.ceil((deadlineMs - base) / 1000))
      } else if (typeof session.remaining_seconds === 'number') {
        this.remainingSeconds = Math.max(0, Math.ceil(session.remaining_seconds))
      }

      const answers: Record<number, LocalAnswer> = {}
      const marked: number[] = []
      for (const item of this.questions) {
        if (item.marked) marked.push(item.question_id)
        if (item.answer) {
          const answeredMs = parseDate(item.answered_at)
          answers[item.question_id] = {
            questionId: item.question_id,
            answer: item.answer,
            updatedAt: answeredMs ?? now(),
            syncedAt: answeredMs ?? now(),
            syncing: false,
            error: null,
            timeSpentSeconds: item.time_spent_seconds ?? null,
            answerVersion: item.question_version_id ?? null,
            answerSnapshot: item.answer_snapshot ?? null,
          }
        } else if (
          item.time_spent_seconds !== undefined ||
          item.question_version_id !== undefined ||
          item.answer_snapshot !== undefined
        ) {
          // 保留服务端快照元数据，便于切题/交卷时补齐时间、版本和标记。
          answers[item.question_id] = {
            questionId: item.question_id,
            answer: '',
            updatedAt: now(),
            syncedAt: now(),
            syncing: false,
            error: null,
            timeSpentSeconds: item.time_spent_seconds ?? null,
            answerVersion: item.question_version_id ?? null,
            answerSnapshot: item.answer_snapshot ?? null,
          }
        }
      }
      this.answers = answers
      this.marked = marked
      const serverIndex = session.current_index
      if (typeof serverIndex === 'number' && Number.isFinite(serverIndex)) {
        this.currentIndex = Math.max(0, Math.min(this.questions.length - 1, Math.trunc(serverIndex)))
      } else {
        this.currentIndex = Math.min(this.currentIndex, Math.max(this.questions.length - 1, 0))
      }
    },

    goTo(index: number): void {
      if (index < 0 || index >= this.questions.length) return
      this.flushScheduledFor(this.currentQuestion?.question_id)
      this.currentIndex = index
    },
    next(): void {
      this.goTo(this.currentIndex + 1)
    },
    prev(): void {
      this.goTo(this.currentIndex - 1)
    },

    toggleMark(questionId?: number): void {
      const id = questionId ?? this.currentQuestion?.question_id
      if (id === undefined) return
      const next = !this.marked.includes(id)
      this.marked = next ? [...this.marked, id] : this.marked.filter((item) => item !== id)
      // 标记立即上报，切题/交卷前无需再等待防抖。
      if (this.sessionId && this.status !== 'finished') {
        void practiceApi
          .saveAnswer(this.sessionId, {
            question_id: id,
            marked: next,
            answer: this.answers[id]?.answer ?? '',
            ...(this.answers[id]?.timeSpentSeconds !== undefined
              ? { time_spent_seconds: this.answers[id]?.timeSpentSeconds }
              : {}),
            ...(this.answers[id]?.answerVersion !== undefined
              ? { answer_version: this.answers[id]?.answerVersion }
              : {}),
          })
          .catch(() => undefined)
      }
    },
    isMarked(questionId: number): boolean {
      return this.marked.includes(questionId)
    },

    async selectAnswer(questionId: number, answer: string, timeSpentSeconds?: number): Promise<void> {
      if (this.status === 'finished' || this.submitting) return
      const previous = this.answers[questionId]
      const stamp = Math.max(now(), (previous?.updatedAt ?? 0) + 1)
      // 从服务端元数据恢复的空答案尚未保存作答文本，用户作答后必须重新同步。
      const baseSyncedAt = previous?.answer ? previous.syncedAt : null
      this.answers[questionId] = {
        questionId,
        answer,
        updatedAt: stamp,
        syncedAt: baseSyncedAt,
        syncing: false,
        error: null,
        timeSpentSeconds: timeSpentSeconds ?? previous?.timeSpentSeconds,
        answerVersion: previous?.answerVersion,
        answerSnapshot: previous?.answerSnapshot,
      }
      await this.syncAnswer(questionId, timeSpentSeconds)
    },

    selectAnswerDebounced(questionId: number, answer: string, timeSpentSeconds?: number): void {
      if (this.status === 'finished' || this.submitting) return
      const previous = this.answers[questionId]
      const stamp = Math.max(now(), (previous?.updatedAt ?? 0) + 1)
      const baseSyncedAt = previous?.answer ? previous.syncedAt : null
      this.answers[questionId] = {
        questionId,
        answer,
        updatedAt: stamp,
        syncedAt: baseSyncedAt,
        syncing: false,
        error: null,
        timeSpentSeconds: timeSpentSeconds ?? previous?.timeSpentSeconds,
        answerVersion: previous?.answerVersion,
        answerSnapshot: previous?.answerSnapshot,
      }
      this.scheduleSync(questionId, timeSpentSeconds)
    },

    scheduleSync(questionId: number, timeSpentSeconds?: number): void {
      if (this.status === 'finished' || this.submitting) return
      const existing = this.syncTimers[questionId]
      if (existing !== undefined) clearTimeout(existing)
      this.syncTimers[questionId] = setTimeout(() => {
        delete this.syncTimers[questionId]
        void this.syncAnswer(questionId, timeSpentSeconds)
      }, AUTOSAVE_DEBOUNCE_MS)
    },

    async flushScheduled(): Promise<number> {
      const entries = Object.entries(this.syncTimers)
      for (const [, timer] of entries) clearTimeout(timer)
      this.syncTimers = {}
      return this.flushPending()
    },

    cancelScheduled(): void {
      for (const [, timer] of Object.entries(this.syncTimers)) clearTimeout(timer)
      this.syncTimers = {}
    },

    flushScheduledFor(questionId: number | undefined): void {
      if (questionId === undefined) return
      const timer = this.syncTimers[questionId]
      if (timer === undefined) return
      clearTimeout(timer)
      delete this.syncTimers[questionId]
      void this.syncAnswer(questionId)
    },

    async syncAnswer(questionId: number, timeSpentSeconds?: number): Promise<boolean> {
      const local = this.answers[questionId]
      if (!local || !this.sessionId) return false
      if (!this.online) {
        this.syncError = '网络已断开，答案暂存本地，恢复后自动同步'
        return false
      }
      if (!local.answer) return true
      const sending = local.updatedAt
      this.answers[questionId] = { ...local, syncing: true, error: null }
      try {
        const payload: Record<string, unknown> = {
          question_id: questionId,
          answer: local.answer,
          time_spent_seconds: timeSpentSeconds ?? local.timeSpentSeconds ?? 0,
          marked: this.marked.includes(questionId),
        }
        if (local.answerVersion !== undefined && local.answerVersion !== null) {
          payload.answer_version = local.answerVersion
        }
        const result: AnswerResult = await practiceApi.saveAnswer(this.sessionId, payload)
        const current = this.answers[questionId]
        if (current && current.updatedAt > sending) {
          this.answers[questionId] = { ...current, syncing: false, error: null }
          return false
        }
        this.answers[questionId] = {
          questionId,
          answer: local.answer,
          updatedAt: sending,
          syncedAt: now(),
          syncing: false,
          error: null,
          timeSpentSeconds: timeSpentSeconds ?? local.timeSpentSeconds ?? 0,
          answerVersion: local.answerVersion,
          answerSnapshot: local.answerSnapshot,
        }
        this.applyGrade(questionId, result)
        this.syncError = ''
        this.syncedCount += 1
        return true
      } catch (error) {
        this.answers[questionId] = {
          ...this.answers[questionId],
          syncing: false,
          error: errorText(error, '答案同步失败'),
        }
        this.syncError = '部分答案未同步，网络恢复后将自动重试'
        return false
      }
    },

    applyGrade(questionId: number, result: AnswerResult): void {
      const item = this.questions.find((row) => row.question_id === questionId)
      if (!item) return
      const correct = result.correct ?? result.is_correct ?? null
      item.is_correct = correct
      if (result.correct_answer && item.question) item.question.answer = result.correct_answer
      if (result.explanation && item.question) item.question.explanation = result.explanation
    },

    async flushPending(): Promise<number> {
      if (!this.sessionId || this.status === 'finished') return 0
      this.cancelScheduled()
      const pending = Object.values(this.answers)
        .filter((item) => item.answer && (item.syncedAt === null || item.error !== null))
        .sort((a, b) => a.updatedAt - b.updatedAt)
      let ok = 0
      for (const item of pending) {
        const latest = this.answers[item.questionId]
        if (!latest || latest.updatedAt !== item.updatedAt) continue
        if (await this.syncAnswer(item.questionId)) ok += 1
      }
      return ok
    },

    /**
     * 交卷：先 flush 未保存答案，再携带 finish_token 调用幂等接口。
     * 重复调用（刷新/自动交卷/用户点击）共享同一 token，不会重复计分。
     */
    async finish(reason: FinishRequest['reason'] = 'manual'): Promise<PracticeSession | null> {
      if (this.isFinished && this.finishResult) return this.finishResult
      if (!this.sessionId || this.submitting) return null
      this.submitting = true
      try {
        await this.flushPending()
        const payload: FinishRequest = {
          finish_token: this.finishToken ?? undefined,
          reason,
        }
        const session =
          this.mode === 'exam'
            ? await examApi.finish(this.sessionId, payload)
            : await practiceApi.finish(this.sessionId, payload)
        if (session?.finish_token) this.finishToken = session.finish_token
        this.status = 'finished'
        this.finishedAt = session.finished_at ?? new Date().toISOString()
        this.finishResult = session
        this.autoFinishReason = typeof reason === 'string' ? reason : 'manual'
        return session
      } catch (error) {
        this.syncError = errorText(error, '交卷失败，请重试')
        return null
      } finally {
        this.submitting = false
      }
    },

    /** 倒计时归零或加载已完成会话时触发的服务端幂等自动交卷（只触发一次）。 */
    async autoFinish(reason: FinishRequest['reason'] = 'timeout'): Promise<PracticeSession | null> {
      if (this.autoFinishTriggered && reason !== 'timeout') return this.finishResult
      if (this.isFinished) return this.finishResult
      this.autoFinishTriggered = true
      this.autoFinishReason = typeof reason === 'string' ? reason : 'timeout'
      return this.finish(this.autoFinishReason)
    },

    /** 考试倒计时：优先用服务端 deadline 校正，否则本地递减。 */
    tick(seconds = 1): void {
      if (this.remainingSeconds === null) return
      const server = this.serverRemainingSeconds
      if (server !== null) {
        this.remainingSeconds = server
        if (server === 0 && !this.isFinished && !this.autoFinishTriggered) {
          void this.autoFinish('timeout')
        }
        return
      }
      this.remainingSeconds = Math.max(0, this.remainingSeconds - seconds)
      if (this.remainingSeconds === 0 && !this.isFinished && !this.autoFinishTriggered) {
        void this.autoFinish('timeout')
      }
    },
    setRemaining(seconds: number | null): void {
      this.remainingSeconds = seconds
    },
  },
})
