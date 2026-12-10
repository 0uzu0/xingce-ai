<script setup lang="ts">
import { computed, ref } from 'vue'
import { NButton, NCard, NInputNumber, NRadioGroup, NRadio, NSpace, NTag, useMessage } from 'naive-ui'
import { api, ApiError } from '@/api'
import PageHeader from '@/components/PageHeader.vue'
import StatePanel from '@/components/StatePanel.vue'

interface PracticeQuestion {
  id: number | string
  stem?: string
  content?: string
  question?: { id: number | string; stem?: string; content?: string }
  options?: Array<{ key: string; text: string }>
}

interface Session {
  id: number | string
  questions?: PracticeQuestion[]
  items?: PracticeQuestion[]
  total?: number
}

const message = useMessage()
const loading = ref(false)
const creating = ref(false)
const session = ref<Session | null>(null)
const error = ref('')
const answers = ref<Record<string, string>>({})
const count = ref(10)
const submitted = ref(false)
const result = ref<{ score?: number; correct?: number; total?: number } | null>(null)

const questions = computed(() => session.value?.questions || session.value?.items || [])

function qid(q: PracticeQuestion) {
  return String(q.id || q.question?.id || '')
}

function stem(q: PracticeQuestion) {
  return q.stem || q.content || q.question?.stem || q.question?.content || '（暂无题干）'
}

function optionsOf(q: PracticeQuestion) {
  return q.options || []
}

async function start() {
  creating.value = true
  error.value = ''
  submitted.value = false
  result.value = null
  answers.value = {}
  try {
    const created = await api.post<Session>('/practice/sessions', { count: count.value })
    if (created?.id !== undefined && (!created.questions && !created.items)) {
      const full = await api.get<Session>(`/practice/sessions/${encodeURIComponent(String(created.id))}`)
      session.value = { ...created, ...full }
    } else {
      session.value = created
    }
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '创建练习会话失败'
    session.value = null
  } finally {
    creating.value = false
    loading.value = false
  }
}

async function submitAnswer(q: PracticeQuestion) {
  if (!session.value) return
  const answer = answers.value[qid(q)]
  if (!answer) {
    message.warning('请先选择答案')
    return
  }
  try {
    await api.post(`/practice/sessions/${encodeURIComponent(String(session.value.id))}/answers`, {
      question_id: q.id || q.question?.id,
      answer,
    })
    message.success('答案已记录')
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : '提交答案失败')
  }
}

async function finish() {
  if (!session.value) return
  try {
    result.value = await api.post<{ score?: number; correct?: number; total?: number }>(
      `/practice/sessions/${encodeURIComponent(String(session.value.id))}/submit`,
      { answers: answers.value },
    )
    submitted.value = true
    message.success('练习已提交')
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : '交卷失败')
  }
}
</script>

<template>
  <div class="min-w-0">
    <PageHeader label="专项练习" description="按题量创建练习会话，逐题作答后统一交卷。" />
    <n-card class="mb-4 rounded-xl shadow-card">
      <n-space wrap align="center" :size="12">
        <span class="text-sm text-muted">题量</span>
        <n-input-number v-model:value="count" :min="1" :max="100" class="!w-32" />
        <n-button type="primary" :loading="creating" @click="start">{{ session ? '重新开始' : '开始练习' }}</n-button>
        <n-button v-if="session" secondary @click="finish">交卷</n-button>
      </n-space>
    </n-card>

    <n-card class="rounded-xl shadow-card">
      <StatePanel
        :error="error"
        :empty="!session && !loading"
        empty-description="点击「开始练习」创建会话，数据将在服务端就绪后显示"
        :min-height="240"
      >
        <div v-if="result" class="mb-5 rounded-xl bg-emerald-50 p-4 text-sm text-emerald-800">
          练习结果：{{ result.score ?? '—' }} 分，答对 {{ result.correct ?? '—' }} / {{ result.total ?? questions.length }} 题
        </div>
        <div v-for="(q, index) in questions" :key="qid(q) || index" class="mb-5 border-b border-slate-100 pb-5 last:border-0">
          <div class="mb-3 flex items-start gap-2">
            <n-tag size="small" type="primary">{{ index + 1 }}</n-tag>
            <p class="min-w-0 break-words text-sm font-medium leading-6 text-ink">{{ stem(q) }}</p>
          </div>
          <n-radio-group v-model:value="answers[qid(q)]" class="w-full" :disabled="submitted">
            <n-space vertical class="w-full">
              <n-radio v-for="opt in optionsOf(q)" :key="opt.key" :value="opt.key" class="break-words">
                {{ opt.key }}. {{ opt.text }}
              </n-radio>
            </n-space>
          </n-radio-group>
          <n-button v-if="!submitted" size="tiny" tertiary class="mt-3" @click="submitAnswer(q)">提交本题</n-button>
        </div>
        <div v-if="session && questions.length === 0" class="py-8 text-center text-sm text-muted">
          服务端已创建会话（ID: {{ session.id }}），但未返回题目数据。
        </div>
      </StatePanel>
    </n-card>
  </div>
</template>
