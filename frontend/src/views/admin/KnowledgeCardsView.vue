<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import {
  NAlert,
  NButton,
  NForm,
  NFormItem,
  NInput,
  NModal,
  NSelect,
  NTabPane,
  NTabs,
  NTag,
  useMessage,
} from 'naive-ui'
import * as knowledgeApi from '@/api/knowledge'
import * as adminApi from '@/api/admin'
import { ApiError } from '@/api'
import type { KnowledgeCard, KnowledgeImpactReport, KnowledgePoint } from '@/types/api'
import PageHeader from '@/components/common/PageHeader.vue'
import StatCard from '@/components/common/StatCard.vue'
import DataCard from '@/components/common/DataCard.vue'
import SearchBar from '@/components/common/SearchBar.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import LoadingState from '@/components/common/LoadingState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import { formatNumber } from '@/utils/format'

type TabKey = 'all' | 'published' | 'draft' | 'pending_review'
type StatusTone = 'success' | 'default' | 'warning'

interface CreateForm {
  point_id: number | null
  title: string
  content: string
  status: string
}

const message = useMessage()

const cards = ref<KnowledgeCard[]>([])
const points = ref<KnowledgePoint[]>([])
const loading = ref(true)
const error = ref('')
const pointsUnavailable = ref(false)

const tab = ref<TabKey>('all')
const search = ref('')

const showDetail = ref(false)
const selectedCard = ref<KnowledgeCard | null>(null)

const showCreate = ref(false)
const submitting = ref(false)
const formError = ref('')
const form = reactive<CreateForm>({ point_id: null, title: '', content: '', status: 'draft' })

const showImpact = ref(false)
const impactQids = ref('')
const impactLoading = ref(false)
const impactError = ref('')
const impact = ref<KnowledgeImpactReport | null>(null)

const statusMeta: Record<string, { label: string; tone: StatusTone }> = {
  published: { label: '已发布', tone: 'success' },
  draft: { label: '草稿', tone: 'default' },
  pending_review: { label: '待审核', tone: 'warning' },
}

const statusOptions = [
  { label: '草稿', value: 'draft' },
  { label: '待审核', value: 'pending_review' },
]

const pointNames = computed(() => {
  const map = new Map<number, string>()
  points.value.forEach((point) => map.set(point.id, point.name))
  return map
})

const pointOptions = computed(() =>
  points.value.map((point) => ({
    label: `${point.name}（#${point.id}）`,
    value: point.id,
  })),
)

const stats = computed(() => ({
  total: cards.value.length,
  published: cards.value.filter((card) => card.status === 'published').length,
  draft: cards.value.filter((card) => card.status === 'draft').length,
  pending: cards.value.filter((card) => card.status === 'pending_review').length,
}))

const filteredCards = computed(() => {
  const keyword = search.value.trim().toLowerCase()
  return cards.value.filter((card) => {
    if (tab.value !== 'all' && card.status !== tab.value) return false
    if (!keyword) return true
    return card.title.toLowerCase().includes(keyword) || card.content.toLowerCase().includes(keyword)
  })
})

function statusLabel(status: string): string {
  return statusMeta[status]?.label ?? (status || '未知')
}

function statusTone(status: string): StatusTone {
  return statusMeta[status]?.tone ?? 'default'
}

function pointName(pointId: number | null | undefined): string {
  if (pointId === null || pointId === undefined) return '未关联考点'
  return pointNames.value.get(pointId) ?? `#${pointId}`
}

function preview(content: string): string {
  const text = content.replace(/\s+/g, ' ').trim()
  return text.length > 80 ? `${text.slice(0, 80)}…` : text
}

async function load() {
  loading.value = true
  error.value = ''
  pointsUnavailable.value = false
  const [cardsResult, pointsResult] = await Promise.allSettled([knowledgeApi.listCards(), knowledgeApi.listPoints()])
  if (pointsResult.status === 'fulfilled') {
    points.value = pointsResult.value
  } else {
    points.value = []
    pointsUnavailable.value = true
  }
  if (cardsResult.status === 'fulfilled') {
    cards.value = cardsResult.value
  } else {
    cards.value = []
    error.value = cardsResult.reason instanceof ApiError ? cardsResult.reason.message : '加载知识卡失败'
  }
  loading.value = false
}

function openDetail(card: KnowledgeCard) {
  selectedCard.value = card
  showDetail.value = true
}

function openCreate() {
  formError.value = ''
  form.point_id = null
  form.title = ''
  form.content = ''
  form.status = 'draft'
  showCreate.value = true
}

function reviewNotReady() {
  message.warning('知识卡版本审核请在「知识审核」页按版本操作；本页不再提供假审核按钮')
}

function openImpact() {
  impactQids.value = ''
  impactError.value = ''
  impact.value = null
  showImpact.value = true
}

async function runImpact() {
  const qids = impactQids.value
    .split(/[\s,，;；]+/)
    .map((item) => item.trim())
    .filter(Boolean)
  if (qids.length === 0) {
    impactError.value = '请输入至少一个 qid（可用逗号、空格或换行分隔）'
    return
  }
  impactLoading.value = true
  impactError.value = ''
  impact.value = null
  try {
    impact.value = await adminApi.knowledgeImpact(qids)
  } catch (e) {
    impactError.value = e instanceof ApiError ? e.message : '影响分析失败'
  } finally {
    impactLoading.value = false
  }
}

async function submitCreate() {
  const title = form.title.trim()
  const content = form.content.trim()
  if (form.point_id === null) {
    formError.value = '请选择关联考点'
    return
  }
  if (!title) {
    formError.value = '请填写标题'
    return
  }
  if (!content) {
    formError.value = '请填写内容'
    return
  }
  submitting.value = true
  formError.value = ''
  try {
    await knowledgeApi.createCard({
      point_id: form.point_id,
      title,
      content,
      status: form.status,
    })
    message.success('知识卡创建成功')
    showCreate.value = false
    await load()
  } catch (e) {
    const text = e instanceof ApiError ? e.message : '创建知识卡失败'
    formError.value = text
    message.error(text)
  } finally {
    submitting.value = false
  }
}

onMounted(() => {
  void load()
})
</script>

<template>
  <div class="min-w-0">
    <PageHeader title="知识卡审核" subtitle="知识卡总览、全文查看与新建">
      <template #extra>
        <n-button size="small" secondary :loading="loading" @click="load">刷新</n-button>
        <n-button size="small" secondary @click="openImpact">影响分析</n-button>
        <n-button size="small" type="primary" @click="openCreate">新建知识卡</n-button>
      </template>
    </PageHeader>

    <n-alert type="warning" :bordered="false" class="mb-4">
      后端暂未提供知识卡审核/更新接口（PATCH /knowledge/cards/{id}），本页为只读总览；审核操作将在接口就绪后开放
    </n-alert>

    <div class="grid grid-cols-2 gap-3 lg:grid-cols-4">
      <StatCard label="总数" :value="formatNumber(stats.total)" hint="全部知识卡" tone="primary" />
      <StatCard label="已发布" :value="formatNumber(stats.published)" hint="published" tone="success" />
      <StatCard label="草稿" :value="formatNumber(stats.draft)" hint="draft" tone="warning" />
      <StatCard label="待审核" :value="formatNumber(stats.pending)" hint="pending_review" tone="error" />
    </div>

    <DataCard class="mt-4">
      <div class="flex flex-wrap items-center justify-between gap-2 border-b border-border px-4 pt-3">
        <n-tabs v-model:value="tab" type="line" size="small">
          <n-tab-pane name="all" tab="全部" />
          <n-tab-pane name="published" tab="已发布" />
          <n-tab-pane name="draft" tab="草稿" />
          <n-tab-pane name="pending_review" tab="待审核" />
        </n-tabs>
        <SearchBar v-model="search" placeholder="搜索标题 / 内容…" />
      </div>

      <div class="p-4">
        <loading-state v-if="loading" message="正在加载知识卡…" />
        <error-state v-else-if="error" :message="error" @retry="load" />
        <template v-else-if="filteredCards.length > 0">
          <div class="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            <DataCard v-for="card in filteredCards" :key="card.id" class="flex flex-col">
              <div class="flex flex-1 flex-col p-4">
                <div class="flex items-start justify-between gap-2">
                  <h3 class="min-w-0 break-words text-sm font-semibold text-ink">{{ card.title }}</h3>
                  <n-tag size="small" :type="statusTone(card.status)" :bordered="false">
                    {{ statusLabel(card.status) }}
                  </n-tag>
                </div>
                <p class="mt-1 text-xs text-muted">
                  {{ pointName(card.point_id) }} · v{{ card.version }}
                </p>
                <p class="mt-2 flex-1 whitespace-pre-line break-words text-xs leading-5 text-ink/80">
                  {{ preview(card.content) }}
                </p>
                <div class="mt-3 flex flex-wrap items-center gap-1">
                  <n-button size="tiny" secondary @click="openDetail(card)">查看全文</n-button>
                  <n-button size="tiny" secondary @click="reviewNotReady">版本审核</n-button>
                </div>
              </div>
            </DataCard>
          </div>
          <p class="mt-3 text-xs text-muted">共 {{ formatNumber(filteredCards.length) }} 张知识卡</p>
        </template>
        <empty-state
          v-else
          :message="cards.length > 0 ? '当前筛选条件下暂无知识卡' : '暂无知识卡，请先执行 AI 蒸馏或手动新建'"
        />
      </div>
    </DataCard>

    <n-modal v-model:show="showDetail" preset="card" class="w-[min(720px,92vw)]">
      <template #header>
        <span class="break-words">{{ selectedCard?.title ?? '知识卡' }}</span>
      </template>
      <div v-if="selectedCard" class="space-y-3">
        <div class="flex flex-wrap items-center gap-2 text-xs text-muted">
          <span>{{ pointName(selectedCard.point_id) }}</span>
          <span>v{{ selectedCard.version }}</span>
          <n-tag size="small" :type="statusTone(selectedCard.status)" :bordered="false">
            {{ statusLabel(selectedCard.status) }}
          </n-tag>
        </div>
        <p class="whitespace-pre-line break-words text-sm leading-6 text-ink">{{ selectedCard.content }}</p>
      </div>
    </n-modal>

    <n-modal v-model:show="showCreate" preset="card" title="新建知识卡" class="w-[min(640px,92vw)]">
      <n-form label-placement="top">
        <n-alert v-if="pointsUnavailable" type="warning" :bordered="false" class="mb-3">
          考点列表加载失败，无法选择关联考点，请先重试刷新。
        </n-alert>
        <n-form-item label="关联考点" required>
          <n-select
            v-model:value="form.point_id"
            :options="pointOptions"
            placeholder="选择考点"
            filterable
            clearable
          />
        </n-form-item>
        <n-form-item label="标题" required>
          <n-input v-model:value="form.title" placeholder="知识卡标题" maxlength="120" />
        </n-form-item>
        <n-form-item label="内容" required>
          <n-input
            v-model:value="form.content"
            type="textarea"
            :rows="6"
            placeholder="知识卡正文，支持换行"
          />
        </n-form-item>
        <n-form-item label="状态">
          <n-select v-model:value="form.status" :options="statusOptions" />
        </n-form-item>
        <n-alert v-if="formError" type="error" :bordered="false" class="mb-3">{{ formError }}</n-alert>
        <div class="flex justify-end gap-2">
          <n-button secondary :disabled="submitting" @click="showCreate = false">取消</n-button>
          <n-button type="primary" :loading="submitting" @click="submitCreate">提交</n-button>
        </div>
      </n-form>
    </n-modal>
    <n-modal v-model:show="showImpact" preset="card" title="知识变更影响分析" class="w-[min(760px,94vw)]">
      <n-form label-placement="top">
        <n-form-item label="题目 qid（逗号/空格/换行分隔）" required>
          <n-input
            v-model:value="impactQids"
            type="textarea"
            :rows="2"
            placeholder="例如：2024-gk-001, 2024-gk-002"
          />
        </n-form-item>
        <div class="flex justify-end">
          <n-button type="primary" :loading="impactLoading" @click="runImpact">生成影响报告</n-button>
        </div>
      </n-form>
      <n-alert v-if="impactError" type="error" :bordered="false" class="mt-3">{{ impactError }}</n-alert>
      <template v-if="impact">
        <div class="mt-4 grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
          <div class="rounded border border-border px-3 py-2">
            <div class="text-muted">受影响题目</div>
            <div class="text-base font-semibold text-ink">{{ impact.affected_question_count }}</div>
          </div>
          <div class="rounded border border-border px-3 py-2">
            <div class="text-muted">考点</div>
            <div class="text-base font-semibold text-ink">{{ impact.point_ids.length }}</div>
          </div>
          <div class="rounded border border-border px-3 py-2">
            <div class="text-muted">知识卡</div>
            <div class="text-base font-semibold text-ink">{{ impact.card_ids.length }}</div>
          </div>
          <div class="rounded border border-border px-3 py-2">
            <div class="text-muted">知识关联</div>
            <div class="text-base font-semibold text-ink">{{ impact.relation_ids.length }}</div>
          </div>
        </div>
        <div class="mt-3 flex items-center gap-2">
          <n-tag size="small" :type="impact.rebuild_required ? 'warning' : 'success'" :bordered="false">
            {{ impact.rebuild_required ? '需要重建检索索引' : '无需重建索引' }}
          </n-tag>
          <span class="text-xs text-muted">qid：{{ impact.qids.join(', ') || '—' }}</span>
        </div>
        <pre class="mt-3 max-h-[46vh] overflow-auto whitespace-pre-wrap break-words rounded border border-border bg-slate-50 p-3 text-xs leading-5 text-ink">{{ impact.markdown }}</pre>
      </template>
    </n-modal>

  </div>
</template>
