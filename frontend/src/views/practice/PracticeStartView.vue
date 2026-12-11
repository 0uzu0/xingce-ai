<script setup lang="ts">
import { onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  NAlert,
  NButton,
  NForm,
  NFormItem,
  NInput,
  NInputNumber,
  NSelect,
  NSwitch,
  NTag,
  type FormInst,
  type FormRules,
} from 'naive-ui'
import * as practiceApi from '@/api/practice'
import { ApiError } from '@/api'
import { MODULES } from '@/utils/constants'
import type { PracticeMode } from '@/types/api'
import PageHeader from '@/components/common/PageHeader.vue'
import DataCard from '@/components/common/DataCard.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import { formatDate } from '@/utils/format'

interface PracticeForm {
  mode: PracticeMode
  module: string | null
  second_level: string
  point: string
  qids: string
  paperId: number | null
  limit: number | null
  shuffle: boolean
}

interface LastSession {
  id: number
  at: string
}

const LAST_SESSION_KEY = 'xingce:last-session'

const modeOptions: { label: string; value: PracticeMode }[] = [
  { label: '顺序练习（按题库顺序）', value: 'sequential' },
  { label: '随机练习', value: 'random' },
  { label: '考点专练', value: 'point' },
  { label: '套卷练习', value: 'paper' },
  { label: '错题重练', value: 'wrong' },
  { label: '收藏练习', value: 'favorite' },
]

const router = useRouter()
const formRef = ref<FormInst | null>(null)
const form = reactive<PracticeForm>({
  mode: 'random',
  module: null,
  second_level: '',
  point: '',
  qids: '',
  paperId: null,
  limit: 10,
  shuffle: true,
})
const rules: FormRules = {
  limit: [
    { required: true, type: 'number', message: '请输入题目数量', trigger: ['blur', 'change'] },
    { type: 'number', min: 1, max: 100, message: '题目数量需在 1–100 之间', trigger: ['blur', 'change'] },
    {
      validator: (_rule, value: number | null) => form.mode === 'paper' || (value !== null && value >= 1),
      message: '该模式需要指定题目数量',
      trigger: ['blur', 'change'],
    },
  ],
  paperId: [
    {
      validator: () => form.mode !== 'paper' || form.paperId !== null,
      message: '套卷练习请选择试卷',
      trigger: ['blur', 'change'],
    },
  ],
  qids: [
    {
      validator: () => form.mode !== 'point' || !!form.point.trim() || parseQids().length > 0,
      message: '考点专练请填写考点或题目 ID',
      trigger: ['blur', 'change'],
    },
  ],
}
const moduleOptions = MODULES.map((name) => ({ label: name, value: name }))

const starting = ref(false)
const formError = ref('')
const startError = ref('')
const noMatch = ref(false)
const lastSession = ref<LastSession | null>(null)

function parseQids(): string[] {
  return form.qids
    .split(/[,，\s]+/)
    .map((value) => value.trim())
    .filter(Boolean)
}

function needsPaper(): boolean {
  return form.mode === 'paper'
}

function needsPoint(): boolean {
  return form.mode === 'point'
}

function needsLimit(): boolean {
  return form.mode !== 'paper'
}

watch(
  () => form.mode,
  (mode) => {
    form.shuffle = mode === 'random'
    if (mode === 'paper') form.limit = null
    else if (!form.limit) form.limit = 10
  },
)

async function submit(): Promise<void> {
  if (starting.value) return
  startError.value = ''
  noMatch.value = false
  try {
    await formRef.value?.validate()
  } catch {
    formError.value = '请检查表单配置'
    return
  }
  formError.value = ''
  starting.value = true
  try {
    const payload: Record<string, unknown> = {
      mode: form.mode,
      shuffle: form.shuffle,
    }
    if (form.mode === 'paper') payload.paper_id = form.paperId
    else {
      payload.limit = form.limit ?? 10
      if (form.module) payload.module = form.module
      if (form.second_level.trim()) payload.second_level = form.second_level.trim()
    }
    if (form.point.trim()) payload.point = form.point.trim()
    const qids = parseQids()
    if (qids.length) payload.qids = qids
    const session = await practiceApi.start(payload)
    await router.push({ name: 'practice-session', params: { sessionId: session.id } })
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) {
      noMatch.value = true
      startError.value = ''
    } else {
      noMatch.value = false
      startError.value = error instanceof ApiError ? error.message : '创建练习会话失败，请稍后重试'
    }
  } finally {
    starting.value = false
  }
}

function resetFilters(): void {
  form.module = null
  form.second_level = ''
  form.point = ''
  form.qids = ''
  form.paperId = null
  noMatch.value = false
  formError.value = ''
}

function goQuestionBank(): void {
  void router.push({ name: 'question-bank' })
}

async function startRandomPractice(): Promise<void> {
  resetFilters()
  form.mode = 'random'
  form.limit = 10
  form.shuffle = true
  await submit()
}

function continueLast(): void {
  const target = lastSession.value
  if (!target) return
  void router.push({ name: 'practice-session', params: { sessionId: target.id } })
}

onMounted(() => {
  try {
    const raw = localStorage.getItem(LAST_SESSION_KEY)
    if (!raw) return
    const parsed: unknown = JSON.parse(raw)
    if (typeof parsed !== 'object' || parsed === null) return
    const record = parsed as Record<string, unknown>
    const id = typeof record.id === 'number' ? record.id : Number(record.id)
    const at = typeof record.at === 'string' ? record.at : ''
    if (Number.isFinite(id) && id > 0) lastSession.value = { id, at }
  } catch {
    lastSession.value = null
  }
})
</script>

<template>
  <div class="min-w-0">
    <PageHeader title="专项练习" subtitle="六种练习模式，服务端限时与作答状态自动恢复">
      <template #extra>
        <n-tag v-if="lastSession" size="small" :bordered="false" type="info">
          上次练习 {{ formatDate(lastSession.at) || '时间未知' }}
        </n-tag>
      </template>
    </PageHeader>

    <div class="grid grid-cols-12 gap-4">
      <div class="col-span-12 space-y-4 lg:col-span-8">
        <DataCard>
          <div class="p-4 sm:p-5">
            <h2 class="mb-4 text-base font-semibold text-ink">练习配置</h2>

            <n-alert v-if="startError" type="error" class="mb-4" :bordered="false" closable
              title="创建练习会话失败，请稍后重试" @close="startError = ''">
              {{ startError }}
            </n-alert>

            <template v-else-if="noMatch">
              <EmptyState message="该筛选条件下暂无题目，放宽筛选条件或直接开始随机练习" />
              <div class="mb-4 flex flex-wrap justify-center gap-2">
                <n-button size="small" secondary type="primary" @click="resetFilters">清空筛选</n-button>
                <n-button size="small" type="primary" @click="startRandomPractice">开始随机练习</n-button>
                <n-button size="small" quaternary @click="goQuestionBank">去题库看看</n-button>
              </div>
            </template>

            <n-form ref="formRef" :model="form" :rules="rules" label-placement="top">
              <div class="grid grid-cols-1 gap-x-4 sm:grid-cols-2">
                <n-form-item label="练习模式" path="mode" class="sm:col-span-2">
                  <n-select v-model:value="form.mode" :options="modeOptions" />
                </n-form-item>

                <n-form-item v-if="!needsPaper()" label="模块" path="module">
                  <n-select v-model:value="form.module" :options="moduleOptions" clearable
                    placeholder="不限模块（随机抽取）" />
                </n-form-item>

                <n-form-item v-if="!needsPaper()" label="二级分类（可选）" path="second_level">
                  <n-input v-model:value="form.second_level" clearable placeholder="如：逻辑填空，留空则不限" />
                </n-form-item>

                <n-form-item v-if="needsPoint()" label="考点 / 题目 ID" path="qids">
                  <n-input v-model:value="form.qids" clearable placeholder="填写考点名称，或逗号分隔的题目 ID" />
                </n-form-item>

                <n-form-item v-if="needsPaper()" label="试卷 ID" path="paperId">
                  <n-input-number v-model:value="form.paperId" :min="1" placeholder="输入试卷 ID" class="w-full" />
                </n-form-item>

                <n-form-item label="题目数量" path="limit">
                  <n-input-number v-model:value="form.limit" :min="1" :max="100" :step="1"
                    placeholder="1–100" class="w-full" :disabled="needsPaper()" />
                </n-form-item>

                <n-form-item label="打乱顺序" path="shuffle">
                  <div class="flex h-8 items-center gap-2">
                    <n-switch v-model:value="form.shuffle" />
                    <span class="text-xs text-muted">{{ form.shuffle ? '题目随机排序' : '按题库顺序出题' }}</span>
                  </div>
                </n-form-item>
              </div>
              <p class="text-xs text-muted">
                考点专练可将考点名称填入“考点 / 题目 ID”；如需按题目 ID 抽取，请用逗号分隔。套卷练习按试卷 ID 抽题。
              </p>
            </n-form>

            <p v-if="formError" class="mb-3 text-xs text-error">{{ formError }}</p>

            <div class="mt-2 flex flex-wrap items-center gap-3">
              <n-button type="primary" :loading="starting" :disabled="starting" @click="submit">
                开始练习
              </n-button>
              <span class="text-xs text-muted">练习时长由服务端会话 deadline 决定，刷新后自动恢复倒计时。</span>
            </div>
          </div>
        </DataCard>

        <DataCard>
          <template v-if="lastSession">
            <div class="flex flex-wrap items-center justify-between gap-3 p-4">
              <div class="min-w-0">
                <h3 class="text-sm font-semibold text-ink">继续上次练习</h3>
                <p class="mt-1 text-xs text-muted">
                  会话 #{{ lastSession.id }} · {{ formatDate(lastSession.at) || '时间未知' }}
                </p>
              </div>
              <n-button size="small" secondary type="primary" @click="continueLast">继续作答</n-button>
            </div>
          </template>
          <template v-else>
            <EmptyState message="暂无历史练习记录" />
            <div class="flex justify-center pb-4">
              <n-button size="small" type="primary" @click="startRandomPractice">开始一次练习</n-button>
            </div>
          </template>
        </DataCard>
      </div>

      <div class="col-span-12 lg:col-span-4">
        <DataCard>
          <div class="p-4 sm:p-5">
            <h2 class="text-base font-semibold text-ink">练习规则</h2>
            <ul class="mt-3 space-y-3">
              <li class="flex gap-2.5">
                <span class="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-brand/10 text-xs font-semibold text-brand">1</span>
                <div class="min-w-0">
                  <p class="text-sm font-medium text-ink">顺序 / 随机 / 考点 / 套卷</p>
                  <p class="mt-0.5 text-xs leading-relaxed text-muted">按模式抽取题目，支持试卷、考点与题目 ID。</p>
                </div>
              </li>
              <li class="flex gap-2.5">
                <span class="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-brand/10 text-xs font-semibold text-brand">2</span>
                <div class="min-w-0">
                  <p class="text-sm font-medium text-ink">错题 / 收藏练习</p>
                  <p class="mt-0.5 text-xs leading-relaxed text-muted">错题与收藏模式由服务端按用户数据抽题。</p>
                </div>
              </li>
              <li class="flex gap-2.5">
                <span class="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-brand/10 text-xs font-semibold text-brand">3</span>
                <div class="min-w-0">
                  <p class="text-sm font-medium text-ink">服务端校时与幂等交卷</p>
                  <p class="mt-0.5 text-xs leading-relaxed text-muted">倒计时依据服务端 deadline，与本地时间偏移校正；到 0 自动交卷只触发一次。</p>
                </div>
              </li>
            </ul>
          </div>
        </DataCard>
      </div>
    </div>
  </div>
</template>
