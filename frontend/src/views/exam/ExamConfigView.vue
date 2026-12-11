<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  NAlert,
  NButton,
  NForm,
  NFormItem,
  NInputNumber,
  NSelect,
  NSwitch,
  useMessage,
  type FormInst,
  type FormRules,
} from 'naive-ui'
import * as examsApi from '@/api/exams'
import { ApiError } from '@/api'
import type { ExamGenerateRequest } from '@/types/api'
import { MODULES } from '@/utils/constants'
import { formatDate } from '@/utils/format'
import PageHeader from '@/components/common/PageHeader.vue'
import DataCard from '@/components/common/DataCard.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import LoadingState from '@/components/common/LoadingState.vue'

type GroupMode = 'module' | 'paper'
type RecentStatus = 'running' | 'finished'

interface RecentExam {
  id: number
  title: string
  createdAt: string
  status: RecentStatus
}

const RECENT_KEY = 'xingce:recent-exams'
const MAX_RECENT = 5
const MIN_COUNT = 5
const MAX_COUNT = 100

const router = useRouter()
const message = useMessage()

const formRef = ref<FormInst | null>(null)
const form = reactive<{
  groupMode: GroupMode
  paperId: number | null
  module: string | null
  questionCount: number
  seed: number | null
  shuffle: boolean
}>({
  groupMode: 'module',
  paperId: null,
  module: null,
  questionCount: 20,
  seed: null,
  shuffle: true,
})

const rules: FormRules = {
  questionCount: [
    { required: true, type: 'number', message: '请输入题目数量', trigger: ['blur', 'change'] },
    {
      type: 'number',
      min: MIN_COUNT,
      max: MAX_COUNT,
      message: `题目数量需在 ${MIN_COUNT}–${MAX_COUNT} 之间`,
      trigger: ['blur', 'change'],
    },
  ],
}

const groupModeOptions: { label: string; value: GroupMode }[] = [
  { label: '按模块组卷', value: 'module' },
  { label: '整卷考试', value: 'paper' },
]

const moduleOptions = MODULES.map((name) => ({ label: name, value: name }))

const starting = ref(false)
const errorMessage = ref('')
const recentExams = ref<RecentExam[]>([])

const isEmpty = computed<boolean>(() => recentExams.value.length === 0)

function statusLabel(status: RecentStatus): string {
  return status === 'finished' ? '已完成' : '进行中'
}

function statusType(status: RecentStatus): 'success' | 'warning' {
  return status === 'finished' ? 'success' : 'warning'
}

function readRecent(): RecentExam[] {
  try {
    const raw = localStorage.getItem(RECENT_KEY)
    if (!raw) return []
    const parsed: unknown = JSON.parse(raw)
    if (!Array.isArray(parsed)) return []
    const result: RecentExam[] = []
    for (const item of parsed) {
      if (typeof item !== 'object' || item === null) continue
      const record = item as Partial<RecentExam>
      if (typeof record.id !== 'number' || !Number.isFinite(record.id)) continue
      result.push({
        id: record.id,
        title: typeof record.title === 'string' ? record.title : '未命名模考',
        createdAt: typeof record.createdAt === 'string' ? record.createdAt : '',
        status: record.status === 'finished' ? 'finished' : 'running',
      })
    }
    return result.slice(0, MAX_RECENT)
  } catch {
    return []
  }
}

function writeRecent(list: RecentExam[]): void {
  try {
    localStorage.setItem(RECENT_KEY, JSON.stringify(list.slice(0, MAX_RECENT)))
  } catch {
    // 浏览器禁止写入时静默降级，不影响考试流程
  }
}

function saveRecent(entry: RecentExam): void {
  const rest = recentExams.value.filter((item) => item.id !== entry.id)
  recentExams.value = [entry, ...rest].slice(0, MAX_RECENT)
  writeRecent(recentExams.value)
}

function buildTitle(): string {
  const scope =
    form.groupMode === 'paper'
      ? '整卷模考'
      : form.module
        ? `${form.module}专项模考`
        : '综合模考'
  return `${scope} · ${form.questionCount}题`
}

async function startExam(): Promise<void> {
  if (starting.value) return
  errorMessage.value = ''
  try {
    await formRef.value?.validate()
  } catch {
    errorMessage.value = `请检查表单：题目数量需为 ${MIN_COUNT}–${MAX_COUNT} 的整数`
    return
  }
  starting.value = true
  try {
    const title = buildTitle()
    const payload: ExamGenerateRequest = {
      title,
      question_count: form.questionCount,
      shuffle: form.shuffle,
    }
    if (form.groupMode === 'paper' && form.paperId !== null) payload.paper_id = form.paperId
    if (form.module) payload.module = form.module
    if (form.seed !== null && Number.isFinite(form.seed)) payload.seed = form.seed

    const session = await examsApi.generate(payload)
    saveRecent({
      id: session.id,
      title,
      createdAt: new Date().toISOString(),
      status: 'running',
    })
    message.success('组卷成功，正在进入考试')
    await router.push({ name: 'exam-session', params: { id: session.id } })
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) {
      errorMessage.value = '当前条件下暂无可组卷题目'
    } else if (error instanceof ApiError) {
      errorMessage.value = error.message
    } else {
      errorMessage.value = '组卷失败，请稍后重试'
    }
  } finally {
    starting.value = false
  }
}

async function openRecent(item: RecentExam): Promise<void> {
  if (item.status === 'finished') {
    await router.push({ name: 'exam-report', params: { id: item.id } })
    return
  }
  await router.push({ name: 'exam-session', params: { id: item.id } })
}

function reloadRecent(): void {
  recentExams.value = readRecent()
}

onMounted(reloadRecent)
</script>

<template>
  <div class="min-w-0">
    <PageHeader title="模拟考试" subtitle="按模块或整卷组卷，时长与截止时间由服务端会话决定，交卷后出成绩与解析">
      <template #extra>
        <n-button size="small" secondary :loading="starting" :disabled="starting" @click="startExam">
          开始考试
        </n-button>
      </template>
    </PageHeader>

    <n-alert v-if="errorMessage" type="error" :bordered="false" class="mb-4" closable @close="errorMessage = ''">
      {{ errorMessage }}
    </n-alert>

    <div class="grid grid-cols-12 gap-4">
      <div class="col-span-12 lg:col-span-7">
        <DataCard>
          <div class="p-4 sm:p-5">
            <h2 class="text-base font-semibold text-ink">组卷设置</h2>

            <n-form ref="formRef" :model="form" :rules="rules" label-placement="top" class="mt-4">
              <n-form-item label="组卷方式" path="groupMode">
                <n-select
                  v-model:value="form.groupMode"
                  :options="groupModeOptions"
                  :disabled="starting"
                  placeholder="选择组卷方式"
                />
              </n-form-item>

              <n-form-item v-if="form.groupMode === 'paper'" label="试卷 ID" path="paperId">
                <n-input-number
                  v-model:value="form.paperId"
                  :min="1"
                  :disabled="starting"
                  placeholder="留空则自动选取最新试卷"
                  class="w-full"
                />
              </n-form-item>

              <n-form-item label="考试模块" path="module">
                <n-select
                  v-model:value="form.module"
                  :options="moduleOptions"
                  :disabled="starting || form.groupMode === 'paper'"
                  clearable
                  placeholder="留空则混合全部模块"
                />
              </n-form-item>

              <n-form-item label="题目数量" path="questionCount">
                <n-input-number
                  v-model:value="form.questionCount"
                  :min="MIN_COUNT"
                  :max="MAX_COUNT"
                  :disabled="starting"
                  class="w-full"
                />
              </n-form-item>

              <n-form-item label="随机种子" path="seed">
                <n-input-number
                  v-model:value="form.seed"
                  :min="0"
                  :disabled="starting"
                  placeholder="留空则随机；填写后相同种子题目固定"
                  class="w-full"
                />
              </n-form-item>

              <n-form-item label="打乱题目顺序" path="shuffle">
                <n-switch v-model:value="form.shuffle" :disabled="starting" />
              </n-form-item>
            </n-form>

            <n-button
              type="primary"
              block
              :loading="starting"
              :disabled="starting"
              @click="startExam"
            >
              {{ starting ? '正在组卷…' : '开始考试' }}
            </n-button>
          </div>
        </DataCard>
      </div>

      <div class="col-span-12 lg:col-span-5">
        <DataCard class="mb-4">
          <div class="p-4 sm:p-5">
            <h2 class="text-base font-semibold text-ink">考试规则</h2>
            <ul class="mt-3 space-y-3">
              <li class="flex gap-2.5">
                <span
                  class="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-brand/10 text-xs font-semibold text-brand"
                >1</span>
                <div class="min-w-0">
                  <p class="text-sm font-medium text-ink">题量 5–100 题</p>
                  <p class="mt-0.5 text-xs leading-relaxed text-muted">
                    可按模块抽题或整卷作答，题量在设置页自行选择。
                  </p>
                </div>
              </li>
              <li class="flex gap-2.5">
                <span
                  class="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-brand/10 text-xs font-semibold text-brand"
                >2</span>
                <div class="min-w-0">
                  <p class="text-sm font-medium text-ink">服务端限时</p>
                  <p class="mt-0.5 text-xs leading-relaxed text-muted">
                    考试时长由服务端 deadline_at 决定，页面显示 server_now 校时；倒计时归零自动交卷（finish_token 幂等）。
                  </p>
                </div>
              </li>
              <li class="flex gap-2.5">
                <span
                  class="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-brand/10 text-xs font-semibold text-brand"
                >3</span>
                <div class="min-w-0">
                  <p class="text-sm font-medium text-ink">交卷后出成绩与解析</p>
                  <p class="mt-0.5 text-xs leading-relaxed text-muted">
                    交卷后不可修改答案，成绩报告提供逐题解析与薄弱点分析。
                  </p>
                </div>
              </li>
              <li class="flex gap-2.5">
                <span
                  class="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-brand/10 text-xs font-semibold text-brand"
                >4</span>
                <div class="min-w-0">
                  <p class="text-sm font-medium text-ink">断线可恢复</p>
                  <p class="mt-0.5 text-xs leading-relaxed text-muted">
                    答案实时保存，断网时暂存本地，恢复后自动同步，不丢作答。
                  </p>
                </div>
              </li>
            </ul>
          </div>
        </DataCard>

        <DataCard>
          <div class="p-4 sm:p-5">
            <div class="mb-3 flex items-center justify-between gap-2">
              <h2 class="text-base font-semibold text-ink">最近考试</h2>
              <n-button size="tiny" quaternary @click="reloadRecent">刷新</n-button>
            </div>

            <loading-state v-if="starting" message="正在准备考试…" />
            <empty-state v-else-if="isEmpty" message="暂无考试记录" />
            <ul v-else class="space-y-2">
              <li v-for="item in recentExams" :key="item.id">
                <button
                  type="button"
                  class="w-full rounded-sm border border-border bg-card px-3 py-2.5 text-left transition-colors hover:border-brand/50 hover:bg-[#EFF6FF]"
                  @click="openRecent(item)"
                >
                  <div class="flex items-center justify-between gap-2">
                    <span class="min-w-0 flex-1 truncate text-sm font-medium text-ink">{{ item.title }}</span>
                    <n-tag size="small" :bordered="false" :type="statusType(item.status)">
                      {{ statusLabel(item.status) }}
                    </n-tag>
                  </div>
                  <p class="mt-1 text-xs text-muted">{{ formatDate(item.createdAt, 'YYYY-MM-DD HH:mm') }}</p>
                </button>
              </li>
            </ul>
          </div>
        </DataCard>
      </div>
    </div>
  </div>
</template>
