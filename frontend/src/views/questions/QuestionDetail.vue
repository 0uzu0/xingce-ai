<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NButton, NCard, NRadioGroup, NRadio, NSpace, useMessage } from 'naive-ui'
import { api, ApiError } from '@/api'
import PageHeader from '@/components/PageHeader.vue'
import StatePanel from '@/components/StatePanel.vue'

interface Question {
  id: number | string
  stem?: string
  title?: string
  content?: string
  type?: string
  options?: Array<{ key?: string; label?: string; text?: string; content?: string }> | Record<string, string>
  answer?: string
  explanation?: string
  analysis?: string
}

const route = useRoute()
const router = useRouter()
const message = useMessage()
const loading = ref(true)
const error = ref('')
const question = ref<Question | null>(null)
const selected = ref<string>('')
const checking = ref(false)
const checked = ref(false)

const qid = computed(() => String(route.params.qid || ''))

const optionList = computed(() => {
  const options = question.value?.options
  if (!options) return []
  if (Array.isArray(options)) {
    return options.map((o) => ({
      key: String(o.key || o.label || ''),
      text: o.text || o.content || o.label || '',
    }))
  }
  return Object.entries(options).map(([key, text]) => ({ key, text: String(text) }))
})

async function load() {
  loading.value = true
  error.value = ''
  selected.value = ''
  checked.value = false
  try {
    question.value = await api.get<Question>(`/questions/${encodeURIComponent(qid.value)}`)
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '加载题目详情失败'
  } finally {
    loading.value = false
  }
}

async function submit() {
  if (!selected.value) {
    message.warning('请先选择一个答案')
    return
  }
  checking.value = true
  try {
    const result = await api.post<{ correct?: boolean; answer?: string; explanation?: string }>(
      `/questions/${encodeURIComponent(qid.value)}/answer`,
      { answer: selected.value },
    )
    checked.value = true
    if (result.correct === true) message.success('回答正确')
    else if (result.correct === false) message.warning('回答错误，请查看解析')
    else message.success('答案已提交')
    if (result.explanation && question.value) question.value.explanation = result.explanation
  } catch (e) {
    message.error(e instanceof ApiError ? e.message : '提交答案失败')
  } finally {
    checking.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="min-w-0">
    <PageHeader label="题目详情" :description="`题目 ID：${qid}`" />
    <n-button size="small" quaternary class="mb-4" @click="router.back()">← 返回题库</n-button>
    <n-card class="rounded-xl shadow-card">
      <StatePanel :loading="loading" :error="error" :empty="!question" empty-description="未找到该题目">
        <template v-if="question">
          <p class="mb-5 break-words text-base font-medium leading-7 text-ink">
            {{ question.stem || question.title || question.content || '（暂无题干）' }}
          </p>
          <n-radio-group v-model:value="selected" class="w-full">
            <n-space vertical class="w-full">
              <n-radio
                v-for="opt in optionList"
                :key="opt.key"
                :value="opt.key"
                class="w-full break-words"
              >
                <span class="font-semibold">{{ opt.key }}.</span> {{ opt.text }}
              </n-radio>
            </n-space>
          </n-radio-group>
          <div v-if="!question.options" class="mt-3 rounded-lg bg-amber-50 p-3 text-xs text-amber-700">
            该题目未返回选项数据，请联系管理员检查接口。
          </div>
          <div class="mt-6 flex gap-2">
            <n-button type="primary" :loading="checking" :disabled="!selected" @click="submit">提交答案</n-button>
            <n-button secondary @click="load">重新加载</n-button>
          </div>
          <div v-if="checked" class="mt-5 rounded-lg bg-slate-50 p-4">
            <p class="text-sm font-semibold text-ink">解析</p>
            <p class="mt-2 break-words text-sm text-muted">
              {{ question.explanation || question.analysis || '服务端未返回解析内容。' }}
            </p>
          </div>
        </template>
      </StatePanel>
    </n-card>
  </div>
</template>
