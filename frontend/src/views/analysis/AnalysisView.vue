<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NButton, NTag, useMessage } from 'naive-ui'
import { aiApi } from '@/api/ai'
import { usePracticeSessionStore } from '@/stores/practiceSession'
import type { AnswerSource, TutorCitation } from '@/types/api'
import PageHeader from '@/components/common/PageHeader.vue'
import DataCard from '@/components/common/DataCard.vue'
import LoadingState from '@/components/common/LoadingState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import {
  buildAnswerSections,
  citationLink,
  modelLabel,
  sourceLabel,
} from '@/utils/answerSections'

const route = useRoute()
const router = useRouter()
const sessionId = Number(route.params.sessionId)
const recordId = Number(route.params.recordId)
const store = usePracticeSessionStore()
const message = useMessage()

const answer = ref('')
const sources = ref<AnswerSource[]>([])
const citations = ref<TutorCitation[]>([])
const sections = ref<ReturnType<typeof buildAnswerSections>>([])
const model = ref('')
const source = ref('')
const local = ref(false)
const questionId = ref<number | null>(null)
const questionVersionId = ref<number | null>(null)
const cardVersion = ref<string>('')
const loading = ref(true)
const error = ref('')
const loadingAi = ref(false)

const answerSections = computed(() => buildAnswerSections(answer.value, sections.value))
const sourceText = computed(() => sourceLabel(source.value, local.value))
const modelText = computed(() => modelLabel(model.value, local.value))
const hasSources = computed(() => sources.value.length > 0 || citations.value.length > 0)
const allSources = computed<Array<{ key: string; label: string; type: string; href?: string | null; route?: ReturnType<typeof citationLink>['route'] }>>(() => {
  const view = (item: AnswerSource | TutorCitation, key: string) => {
    const link = citationLink(item)
    return {
      key,
      label: item.label || item.title || (item as { name?: string }).name || '来源',
      type: link.type,
      href: item.url || item.href,
      route: link.route,
    }
  }
  return [
    ...sources.value.map((item, index) => view(item, `source-${index}`)),
    ...citations.value.map((item, index) => view(item, `citation-${index}`)),
  ]
})
const sessionQuestion = computed(() => store.questions.find((item) => item.question_id === recordId) ?? null)

function applyReply(reply: Awaited<ReturnType<typeof aiApi.ask>>): void {
  answer.value = reply.answer ?? ''
  sources.value = Array.isArray(reply.sources) ? reply.sources : []
  citations.value = Array.isArray(reply.citations) ? reply.citations : []
  sections.value = Array.isArray(reply.sections) ? reply.sections : []
  model.value = reply.model ?? ''
  source.value = reply.source ?? (reply as unknown as { source_type?: string | null }).source_type ?? ''
  local.value = Boolean(reply.local)
  questionId.value = reply.question_id ?? null
  questionVersionId.value = reply.question_version_id ?? null
  cardVersion.value = String(reply.card_version ?? (reply as unknown as { cardVersion?: string | number | null }).cardVersion ?? '')
}

async function load(): Promise<void> {
  if (!Number.isFinite(recordId) || recordId <= 0) {
    loading.value = false
    error.value = '无效的答题记录编号'
    return
  }
  loading.value = true
  error.value = ''
  try {
    const reply = await aiApi.explain({
      record_id: recordId,
      question_id: sessionQuestion.value?.question_id,
      question_version_id: sessionQuestion.value?.question_version_id,
    })
    applyReply(reply)
  } catch (e) {
    error.value = e instanceof Error ? e.message : '加载解析失败'
  } finally {
    loading.value = false
  }
}

async function refresh(): Promise<void> {
  if (loadingAi.value) return
  loadingAi.value = true
  try {
    const reply = await aiApi.explain({
      record_id: recordId,
      question_id: sessionQuestion.value?.question_id,
      question_version_id: sessionQuestion.value?.question_version_id,
      force_refresh: true,
    })
    applyReply(reply)
    message.success('已按九段结构重新生成')
  } catch (e) {
    message.error(e instanceof Error ? e.message : '重新生成失败')
  } finally {
    loadingAi.value = false
  }
}

async function openWrongBook(): Promise<void> {
  await router.push({ name: 'wrong-book' })
}

onMounted(async () => {
  if (store.status === 'idle' && Number.isFinite(sessionId) && sessionId > 0) {
    await store.load(sessionId, 'practice')
  }
  await load()
})
</script>

<template>
  <div class="min-w-0">
    <PageHeader title="九段讲题解析" subtitle="官方内容与 AI 内容分别标注；引用区分题目与知识卡">
      <template #extra>
        <n-button size="small" secondary :loading="loadingAi" @click="refresh">重新生成</n-button>
        <n-button size="small" secondary @click="openWrongBook">查看错题本</n-button>
      </template>
    </PageHeader>

    <loading-state v-if="loading" message="正在生成解析…" />
    <error-state v-else-if="error" :message="error" @retry="load" />
    <empty-state v-else-if="!answerSections.length && !answer" message="暂无解析内容" />

    <template v-else>
      <div class="mb-4 flex flex-wrap items-center gap-2 rounded border border-border bg-card px-4 py-3 shadow-card">
        <n-tag size="small" :bordered="false" :type="local ? 'warning' : 'info'">
          {{ sourceText }}
        </n-tag>
        <n-tag size="small" :bordered="false">{{ modelText }}</n-tag>
        <n-tag v-if="questionId" size="small" :bordered="false" type="info">题目 #{{ questionId }}</n-tag>
        <n-tag v-if="questionVersionId" size="small" :bordered="false" type="info">
          题目版本 {{ questionVersionId }}
        </n-tag>
        <n-tag v-if="cardVersion" size="small" :bordered="false" type="info">
          知识卡版本 {{ cardVersion }}
        </n-tag>
        <n-tag v-if="sessionQuestion?.answer_snapshot" size="small" :bordered="false" type="warning">
          含答题快照
        </n-tag>
      </div>

      <div class="space-y-3">
        <DataCard v-for="(section, sectionIndex) in answerSections" :key="section.index ?? section.title ?? sectionIndex">
          <div class="flex flex-col gap-2 p-4 sm:flex-row sm:gap-4">
            <div class="w-full shrink-0 sm:w-36">
              <p class="text-xs font-semibold text-primary">第 {{ (section.index ?? 0) + 1 }} 段</p>
              <p class="mt-0.5 text-sm font-semibold text-ink">{{ section.title }}</p>
            </div>
            <div class="min-w-0 flex-1 whitespace-pre-line text-sm leading-relaxed text-ink">
              {{ section.content }}
              <span v-if="section.local === true" class="ml-2 text-xs text-warning">AI本地</span>
              <span v-else-if="section.source" class="ml-2 text-xs text-muted">来源：{{ section.source }}</span>
              <span v-else class="ml-2 text-xs text-muted">来源：{{ sourceText }}</span>
            </div>
          </div>
        </DataCard>
      </div>

      <DataCard v-if="hasSources" class="mt-4">
        <div class="p-4">
          <p class="mb-3 text-sm font-semibold text-ink">引用来源</p>
          <p class="mb-3 text-xs text-muted">来源可跳转到对应题目或知识卡，未标注类型的来源仅作展示。</p>
          <div class="flex flex-wrap gap-2">
            <template v-for="item in allSources" :key="item.key">
              <n-button
                v-if="item.route"
                size="tiny"
                secondary
                :type="item.type === 'question' ? 'info' : item.type === 'knowledge' ? 'success' : 'default'"
                @click="router.push(item.route!)"
              >
                {{ item.type === 'question' ? '题目' : item.type === 'knowledge' ? '知识卡' : '来源' }}：{{ item.label }}
              </n-button>
              <a
                v-else-if="item.href"
                :href="item.href"
                target="_blank"
                rel="noopener"
                class="rounded border border-border px-2.5 py-1 text-xs text-primary hover:bg-primary/5"
              >
                {{ item.label }}（外链）
              </a>
              <n-tag v-else size="small" :bordered="false">{{ item.label }}</n-tag>
            </template>
          </div>
        </div>
      </DataCard>
    </template>
  </div>
</template>
