<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NButton, NInputNumber, NSelect, NTag, useMessage } from 'naive-ui'
import { generateQuestions } from '@/api/dashboard'
import { DIFFICULTIES, MODULES, difficultyLabel } from '@/utils/constants'
import type { GeneratedQuestion, TrainingValidation } from '@/types/api'
import PageHeader from '@/components/common/PageHeader.vue'
import DataCard from '@/components/common/DataCard.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import LoadingState from '@/components/common/LoadingState.vue'

const route = useRoute()
const router = useRouter()
const message = useMessage()

const loading = ref(false)
const error = ref('')
const point = ref(typeof route.query.point === 'string' ? route.query.point : '')
const module = ref<string | null>(typeof route.query.module === 'string' ? route.query.module : null)
const difficulty = ref<string>('medium')
const count = ref<number>(3)

const questions = ref<GeneratedQuestion[]>([])
const validation = ref<TrainingValidation | null>(null)
const generatedAt = ref('')

const moduleOptions = computed(() => MODULES.map((item) => ({ label: item, value: item })))
const difficultyOptions = computed(() =>
  DIFFICULTIES.map((item) => ({ label: difficultyLabel(item), value: item })),
)

const optionEntries = (question: GeneratedQuestion): { key: string; value: string }[] => {
  const options = question.options ?? {}
  return Object.keys(options)
    .sort()
    .map((key) => ({ key, value: options[key] ?? '' }))
}

function passed(validation: TrainingValidation | null | undefined): boolean | null {
  if (!validation) return null
  if (validation.passed != null) return Boolean(validation.passed)
  if (validation.valid != null) return Boolean(validation.valid)
  return null
}

function validationFlags(validation: TrainingValidation | null | undefined): string[] {
  if (!validation) return []
  const flags: string[] = []
  const unique =
    validation.unique ?? validation.uniqueness ?? validation.uniqueness_check ?? validation.unique_check
  if (unique != null) flags.push(`唯一性：${unique ? '通过' : '未通过'}`)
  const calc =
    validation.calculation_valid ??
    validation.calculation_checked ??
    validation.calculation_passed ??
    validation.calculation_check
  if (calc != null) flags.push(`计算校验：${calc ? '通过' : '未通过'}`)
  return flags
}

function validationIssues(validation: TrainingValidation | null | undefined): string[] {
  if (!validation) return []
  return [
    ...(Array.isArray(validation.issues) ? validation.issues : []),
    ...(Array.isArray(validation.errors) ? validation.errors : []),
    ...(Array.isArray(validation.warnings) ? validation.warnings : []),
  ].filter((item): item is string => typeof item === 'string' && item.length > 0)
}

async function generate(): Promise<void> {
  if (loading.value) return
  if (!point.value.trim()) {
    message.warning('请填写考点')
    return
  }
  if (!Number.isFinite(count.value) || count.value < 1 || count.value > 20) {
    message.warning('生成数量需在 1–20 之间')
    return
  }
  loading.value = true
  error.value = ''
  try {
    const result = await generateQuestions({
      point: point.value.trim(),
      module: module.value ?? undefined,
      difficulty: difficulty.value,
      count: Math.floor(count.value),
    })
    questions.value = Array.isArray(result.questions) ? result.questions : []
    validation.value = result.validation ?? null
    generatedAt.value = new Date().toLocaleTimeString()
    if (!questions.value.length) message.warning('未生成题目，请调整考点后重试')
  } catch (err) {
    error.value = err instanceof Error ? err.message : '生成题目失败'
    questions.value = []
    validation.value = null
  } finally {
    loading.value = false
  }
}

function goPlan(): void {
  void router.push({ name: 'training-plan' })
}

watch(
  () => [route.query.point, route.query.module],
  () => {
    if (typeof route.query.point === 'string') point.value = route.query.point
    if (typeof route.query.module === 'string') module.value = route.query.module
  },
)

onMounted(() => {
  if (point.value.trim() && !questions.value.length) void generate()
})
</script>

<template>
  <div>
    <PageHeader title="AI 生成练习题" subtitle="生成题会标注 AI 标识与校验结果，不冒充真题">
      <template #extra>
        <n-button size="small" secondary @click="goPlan">返回训练计划</n-button>
      </template>
    </PageHeader>

    <DataCard>
      <div class="p-4">
        <div class="grid gap-3 md:grid-cols-4">
          <div class="md:col-span-2">
            <label class="mb-1 block text-xs text-muted">考点（必填）</label>
            <input
              v-model="point"
              type="text"
              maxlength="80"
              placeholder="例如：增长率比较"
              class="w-full rounded border border-border bg-card px-3 py-2 text-sm text-ink outline-none focus:border-primary"
            />
          </div>
          <div>
            <label class="mb-1 block text-xs text-muted">模块</label>
            <NSelect v-model:value="module" :options="moduleOptions" clearable placeholder="不限" />
          </div>
          <div>
            <label class="mb-1 block text-xs text-muted">难度</label>
            <NSelect v-model:value="difficulty" :options="difficultyOptions" />
          </div>
          <div>
            <label class="mb-1 block text-xs text-muted">数量（1–20）</label>
            <NInputNumber v-model:value="count" :min="1" :max="20" class="w-full" />
          </div>
        </div>
        <div class="mt-3 flex flex-wrap items-center gap-2">
          <n-button type="primary" :loading="loading" @click="generate">生成题目</n-button>
          <span class="text-xs text-muted">生成结果仅供训练，不计入真题记录</span>
        </div>
      </div>
    </DataCard>

    <error-state v-if="error" class="mt-4" :message="error" @retry="generate" />

    <template v-if="loading">
      <LoadingState class="mt-4" message="正在生成并校验题目…" />
    </template>
    <template v-else-if="questions.length">
      <DataCard class="mt-4">
        <div class="p-4">
          <div class="mb-3 flex flex-wrap items-center gap-2">
            <h2 class="text-base font-semibold text-ink">生成结果</h2>
            <n-tag size="small" :bordered="false" type="warning">AI 生成 · 非真题</n-tag>
            <n-tag
              v-if="validation"
              size="small"
              :bordered="false"
              :type="passed(validation) === false ? 'error' : 'success'"
            >
              {{ passed(validation) === false ? '校验未通过' : passed(validation) === true ? '校验通过' : '已校验' }}
            </n-tag>
            <span v-if="generatedAt" class="text-xs text-muted">{{ generatedAt }}</span>
          </div>

          <div v-if="validation" class="mb-4 rounded border border-border bg-canvas p-3">
            <p class="text-xs font-semibold text-muted">校验详情</p>
            <div class="mt-1 flex flex-wrap gap-2">
              <n-tag
                v-for="flag in validationFlags(validation)"
                :key="flag"
                size="small"
                :bordered="false"
                :type="flag.includes('未通过') ? 'error' : 'success'"
              >
                {{ flag }}
              </n-tag>
              <span v-if="!validationFlags(validation).length" class="text-xs text-muted">服务端未提供细分校验项</span>
            </div>
            <ul v-if="validationIssues(validation).length" class="mt-2 list-disc pl-5 text-xs text-error">
              <li v-for="(issue, index) in validationIssues(validation)" :key="index">{{ issue }}</li>
            </ul>
          </div>

          <div class="space-y-3">
            <div v-for="(question, index) in questions" :key="question.id ?? index" class="rounded-lg border border-border p-3">
              <div class="flex flex-wrap items-center gap-2">
                <span class="text-sm font-semibold text-ink">#{{ index + 1 }}</span>
                <n-tag size="small" :bordered="false" type="warning">
                  {{ question.is_ai_generated === false ? '未标注来源' : 'is_ai_generated：AI 生成' }}
                </n-tag>
                <n-tag v-if="question.point" size="small" :bordered="false" type="info">{{ question.point }}</n-tag>
                <n-tag v-if="question.difficulty" size="small" :bordered="false">
                  {{ difficultyLabel(String(question.difficulty)) }}
                </n-tag>
                <n-tag
                  v-if="question.validation"
                  size="small"
                  :bordered="false"
                  :type="passed(question.validation) === false ? 'error' : 'success'"
                >
                  单题校验：{{ passed(question.validation) === false ? '未通过' : '通过' }}
                </n-tag>
                <span v-if="question.question_version_id" class="text-xs text-muted">
                  题目版本 {{ question.question_version_id }}
                </span>
              </div>
              <p class="mt-2 whitespace-pre-line break-words text-sm text-ink">
                {{ question.stem || question.question || '（题干缺失）' }}
              </p>
              <ul class="mt-2 space-y-1">
                <li v-for="option in optionEntries(question)" :key="option.key" class="text-sm text-ink">
                  <span class="mr-1 font-semibold">{{ option.key }}.</span>{{ option.value }}
                </li>
              </ul>
              <p class="mt-2 text-sm">
                <span class="text-muted">答案：</span>
                <span class="font-semibold text-success">{{ question.answer || '—' }}</span>
              </p>
              <p class="mt-2 text-xs leading-relaxed text-muted">
                {{ question.explanation || question.analysis || '暂无解析' }}
              </p>
            </div>
          </div>
        </div>
      </DataCard>
    </template>
    <EmptyState v-else class="mt-4" message="填写考点后点击“生成题目”，结果将展示唯一性与计算校验" />
  </div>
</template>
