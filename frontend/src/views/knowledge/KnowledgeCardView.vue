<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NButton, NTag, useMessage } from 'naive-ui'
import * as knowledgeApi from '@/api/knowledge'
import * as questionsApi from '@/api/questions'
import { ApiError } from '@/api'
import PageHeader from '@/components/common/PageHeader.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import LoadingState from '@/components/common/LoadingState.vue'
import type { KnowledgeCard, KnowledgePoint, KnowledgeRelation, Question } from '@/types/api'

interface InlineSegment {
  kind: 'text' | 'bold' | 'code'
  text: string
}

interface RelationView {
  id: number
  type: string
  weight: number | null
  direction: 'out' | 'in'
  otherName: string
}

const route = useRoute()
const router = useRouter()
const message = useMessage()

const loading = ref(true)
const error = ref('')
const cards = ref<KnowledgeCard[]>([])
const points = ref<KnowledgePoint[]>([])
const relations = ref<KnowledgeRelation[]>([])
const relatedQuestions = ref<Question[]>([])
const questionsLoading = ref(false)
const questionsError = ref('')

const cardId = computed<number>(() => Number(String(route.params.id ?? '')))

const card = computed<KnowledgeCard | null>(
  () => cards.value.find((item) => item.id === cardId.value) ?? null,
)

const point = computed<KnowledgePoint | null>(() => {
  const pointId = card.value?.point_id ?? null
  if (pointId === null) return null
  return points.value.find((item) => item.id === pointId) ?? null
})

const STATUS_LABEL: Record<string, string> = {
  published: '已发布',
  draft: '草稿',
  pending_review: '待审核',
}

const statusLabel = computed<string>(() => {
  const status = card.value?.status ?? ''
  return STATUS_LABEL[status] ?? status
})

const statusType = computed<'success' | 'warning' | 'default' | 'error'>(() => {
  const status = card.value?.status ?? ''
  if (status === 'published') return 'success'
  if (status === 'pending_review') return 'warning'
  if (status === 'draft') return 'default'
  return 'error'
})

/** 极简内联解析：仅识别 **粗体** 与 `代码`，不引入 markdown 库。 */
function parseInline(line: string): InlineSegment[] {
  const segments: InlineSegment[] = []
  const pattern = /\*\*([^*]+)\*\*|`([^`]+)`/g
  let cursor = 0
  let match = pattern.exec(line)
  while (match !== null) {
    if (match.index > cursor) segments.push({ kind: 'text', text: line.slice(cursor, match.index) })
    if (match[1] !== undefined) segments.push({ kind: 'bold', text: match[1] })
    else segments.push({ kind: 'code', text: match[2] ?? '' })
    cursor = match.index + match[0].length
    match = pattern.exec(line)
  }
  if (cursor < line.length) segments.push({ kind: 'text', text: line.slice(cursor) })
  if (segments.length === 0) segments.push({ kind: 'text', text: '' })
  return segments
}

const contentLines = computed<InlineSegment[][]>(() => {
  const content = card.value?.content ?? ''
  return content.split('\n').map(parseInline)
})

const relatedRelations = computed<RelationView[]>(() => {
  const pointId = card.value?.point_id ?? null
  if (pointId === null) return []
  const nameOf = (id: number | null | undefined): string => {
    if (id === null || id === undefined) return '未知考点'
    return points.value.find((item) => item.id === id)?.name ?? `考点 #${id}`
  }
  return relations.value
    .filter((relation) => relation.from_point_id === pointId || relation.to_point_id === pointId)
    .map((relation) => {
      const outgoing = relation.from_point_id === pointId
      return {
        id: relation.id,
        type: relation.relation_type,
        weight: relation.weight ?? null,
        direction: outgoing ? 'out' : 'in',
        otherName: nameOf(outgoing ? relation.to_point_id : relation.from_point_id),
      }
    })
})

async function copyContent(): Promise<void> {
  if (!card.value) return
  const text = `${card.value.title}\n\n${card.value.content}`
  try {
    await navigator.clipboard.writeText(text)
    message.success('已复制全文')
  } catch {
    window.prompt('复制失败，请手动复制以下内容：', text)
  }
}

function askAi(): void {
  if (!card.value) return
  void router.push({ name: 'ai-assistant', query: { q: card.value.title } })
}

function backToKnowledge(): void {
  void router.push({ name: 'knowledge' })
}

function openQuestion(question: Question): void {
  void router.push({ name: 'question-detail', params: { qid: question.qid } })
}

async function loadRelatedQuestions(): Promise<void> {
  questionsLoading.value = true
  questionsError.value = ''
  try {
    const result = await questionsApi.list({ limit: 5 })
    relatedQuestions.value = result.items
  } catch (err) {
    questionsError.value = err instanceof ApiError ? err.message : '加载推荐题目失败'
    relatedQuestions.value = []
  } finally {
    questionsLoading.value = false
  }
}

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const [cardList, pointList, relationList] = await Promise.all([
      knowledgeApi.listCards(),
      knowledgeApi.listPoints(),
      knowledgeApi.listRelations(),
    ])
    cards.value = cardList
    points.value = pointList
    relations.value = relationList
  } catch (err) {
    error.value = err instanceof ApiError ? err.message : '加载知识卡失败'
  } finally {
    loading.value = false
  }
  void loadRelatedQuestions()
}

onMounted(load)
</script>

<template>
  <div>
    <PageHeader title="知识卡详情" subtitle="查看考点知识卡全文、关联考点与推荐题目">
      <template #extra>
        <NButton size="small" quaternary @click="backToKnowledge">返回知识库</NButton>
      </template>
    </PageHeader>

    <LoadingState v-if="loading" />
    <ErrorState v-else-if="error" :message="error" @retry="load" />
    <ErrorState
      v-else-if="!card"
      message="知识卡不存在"
      @retry="backToKnowledge"
    />

    <div v-else class="grid gap-4 lg:grid-cols-[1fr_20rem]">
      <section class="min-w-0 rounded-lg border border-border bg-card p-5 shadow-card">
        <div class="flex flex-wrap items-start justify-between gap-2">
          <h2 class="min-w-0 break-words text-lg font-bold text-ink">{{ card.title }}</h2>
          <div class="flex shrink-0 items-center gap-1.5">
            <NTag size="small" :type="statusType">{{ statusLabel }}</NTag>
            <NTag size="small" round :bordered="false">v{{ card.version }}</NTag>
          </div>
        </div>
        <p class="mt-1.5 text-xs text-muted">
          所属考点：{{ point?.name ?? '未关联考点' }}
          <span v-if="point?.subject" class="ml-2">学科：{{ point.subject }}</span>
        </p>

        <div class="mt-4 border-t border-border pt-4">
          <div
            v-for="(line, lineIndex) in contentLines"
            :key="lineIndex"
            class="min-h-[1.25rem] break-words text-sm leading-relaxed text-ink"
          >
            <template v-for="(segment, segmentIndex) in line" :key="segmentIndex">
              <strong v-if="segment.kind === 'bold'" class="font-semibold">{{ segment.text }}</strong>
              <code
                v-else-if="segment.kind === 'code'"
                class="rounded bg-canvas px-1 py-0.5 font-mono text-[0.85em] text-brand-dark"
              >{{ segment.text }}</code>
              <span v-else>{{ segment.text }}</span>
            </template>
          </div>
        </div>

        <div class="mt-5 flex flex-wrap items-center gap-2 border-t border-border pt-4">
          <NButton size="small" type="primary" secondary @click="copyContent">复制全文</NButton>
          <NButton size="small" quaternary @click="askAi">向 AI 提问此考点</NButton>
        </div>
      </section>

      <aside class="flex min-w-0 flex-col gap-4">
        <section class="rounded-lg border border-border bg-card p-4 shadow-card">
          <h3 class="text-sm font-semibold text-ink">关联关系</h3>
          <EmptyState v-if="relatedRelations.length === 0" message="该考点暂无关联关系" />
          <ul v-else class="mt-2 space-y-2">
            <li
              v-for="relation in relatedRelations"
              :key="relation.id"
              class="rounded-sm bg-canvas px-2.5 py-2"
            >
              <div class="flex items-center justify-between gap-2 text-xs">
                <NTag size="tiny" :bordered="false" type="info">{{ relation.type }}</NTag>
                <span class="text-muted">
                  {{ relation.direction === 'out' ? '→' : '←' }}
                  <span v-if="relation.weight !== null">权重 {{ relation.weight }}</span>
                  <span v-else>权重 —</span>
                </span>
              </div>
              <p class="mt-1 truncate text-sm text-ink">{{ relation.otherName }}</p>
            </li>
          </ul>
        </section>

        <section class="rounded-lg border border-border bg-card p-4 shadow-card">
          <h3 class="text-sm font-semibold text-ink">同模块推荐</h3>
          <p class="mt-1 text-xs text-muted">暂无按考点检索题目的接口，以下为题库推荐</p>
          <LoadingState v-if="questionsLoading" message="加载推荐题目…" />
          <ErrorState v-else-if="questionsError" :message="questionsError" @retry="loadRelatedQuestions" />
          <EmptyState v-else-if="relatedQuestions.length === 0" message="暂无推荐题目" />
          <ul v-else class="mt-2 space-y-2">
            <li v-for="question in relatedQuestions" :key="question.id">
              <button
                type="button"
                class="w-full rounded-sm bg-canvas px-2.5 py-2 text-left transition-colors hover:bg-brand-light"
                @click="openQuestion(question)"
              >
                <span class="block text-xs text-muted">{{ question.qid }} · {{ question.module ?? '未分类' }}</span>
                <span class="mt-0.5 line-clamp-2 block text-sm text-ink">{{ question.stem }}</span>
              </button>
            </li>
          </ul>
        </section>
      </aside>
    </div>
  </div>
</template>
