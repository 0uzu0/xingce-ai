<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NButton, NInput, NSwitch, NTag, NTree, type TreeOption } from 'naive-ui'
import * as knowledgeApi from '@/api/knowledge'
import { ApiError } from '@/api'
import PageHeader from '@/components/common/PageHeader.vue'
import StatCard from '@/components/common/StatCard.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import LoadingState from '@/components/common/LoadingState.vue'
import KnowledgeCardItem from '@/components/knowledge/KnowledgeCardView.vue'
import type { KnowledgeCard, KnowledgePoint, KnowledgeRelation } from '@/types/api'

const router = useRouter()
const route = useRoute()

/** 列表筛选状态，与 URL query 一一对应（本页无分页）。 */
interface Filters {
  keyword: string
  publishedOnly: boolean
  pointId: number | null
  subject: string | null
}

const DEFAULTS: Filters = {
  keyword: '',
  publishedOnly: false,
  pointId: null,
  subject: null,
}

const loading = ref(true)
const error = ref('')
const points = ref<KnowledgePoint[]>([])
const cards = ref<KnowledgeCard[]>([])
const relations = ref<KnowledgeRelation[]>([])

const keyword = ref(DEFAULTS.keyword)
const publishedOnly = ref(DEFAULTS.publishedOnly)
const selectedKeys = ref<string[]>([])
const selectedPointId = ref<number | null>(DEFAULTS.pointId)
const selectedSubject = ref<string | null>(DEFAULTS.subject)

/** URL 中带回来的考点选择，等数据加载完成后再还原到树上。 */
let pendingPointId: number | null = null
let pendingSubject: string | null = null

const STATUS_LABEL: Record<string, string> = {
  published: '已发布',
  draft: '草稿',
  pending_review: '待审核',
}

const pointById = computed<Map<number, KnowledgePoint>>(() => {
  const map = new Map<number, KnowledgePoint>()
  for (const point of points.value) map.set(point.id, point)
  return map
})

const childrenByParent = computed<Map<number, KnowledgePoint[]>>(() => {
  const map = new Map<number, KnowledgePoint[]>()
  for (const point of points.value) {
    const parentId = point.parent_id ?? null
    if (parentId === null || !pointById.value.has(parentId)) continue
    const list = map.get(parentId) ?? []
    list.push(point)
    map.set(parentId, list)
  }
  return map
})

/** 顶层节点：没有 parent_id，或父节点已不在返回集合中（脏数据兜底）。 */
const rootPoints = computed<KnowledgePoint[]>(() =>
  points.value.filter((point) => {
    const parentId = point.parent_id ?? null
    return parentId === null || !pointById.value.has(parentId)
  }),
)

function toTreeNode(point: KnowledgePoint): TreeOption {
  const children = childrenByParent.value.get(point.id) ?? []
  return {
    key: `p:${point.id}`,
    label: point.name,
    children: children.length > 0 ? children.map(toTreeNode) : undefined,
  }
}

/** subject → 顶层考点 → 子考点 的树。 */
const treeData = computed<TreeOption[]>(() => {
  const groups = new Map<string, KnowledgePoint[]>()
  for (const point of rootPoints.value) {
    const subject = (point.subject ?? '').trim() || '未分类'
    const list = groups.get(subject) ?? []
    list.push(point)
    groups.set(subject, list)
  }
  return Array.from(groups.entries()).map(([subject, list]) => ({
    key: `s:${subject}`,
    label: subject,
    children: list.map(toTreeNode),
  }))
})

/** 选中考点及其全部后代，用于卡片过滤。 */
const pointScope = computed<Set<number>>(() => {
  const scope = new Set<number>()
  if (selectedPointId.value === null) return scope
  const walk = (id: number): void => {
    scope.add(id)
    for (const child of childrenByParent.value.get(id) ?? []) walk(child.id)
  }
  walk(selectedPointId.value)
  return scope
})

const visibleCards = computed<KnowledgeCard[]>(() =>
  cards.value.filter((card) => {
    if (publishedOnly.value && card.status !== 'published') return false
    const pointId = card.point_id ?? null
    if (selectedPointId.value !== null) return pointId !== null && pointScope.value.has(pointId)
    if (selectedSubject.value !== null) {
      const point = pointId !== null ? pointById.value.get(pointId) : undefined
      return ((point?.subject ?? '').trim() || '未分类') === selectedSubject.value
    }
    return true
  }),
)

const filterLabel = computed<string>(() => {
  if (selectedPointId.value !== null) {
    return pointById.value.get(selectedPointId.value)?.name ?? '全部考点'
  }
  if (selectedSubject.value !== null) return selectedSubject.value
  return '全部考点'
})

const initialized = computed(() => points.value.length > 0 || cards.value.length > 0)

function statusLabel(status: string): string {
  return STATUS_LABEL[status] ?? status
}

function statusType(status: string): 'success' | 'warning' | 'default' | 'error' {
  if (status === 'published') return 'success'
  if (status === 'pending_review') return 'warning'
  if (status === 'draft') return 'default'
  return 'error'
}

function pointName(card: KnowledgeCard): string {
  const pointId = card.point_id ?? null
  if (pointId === null) return '未关联考点'
  return pointById.value.get(pointId)?.name ?? '未关联考点'
}

function onSelect(keys: Array<string | number>): void {
  selectedKeys.value = keys.map((key) => String(key))
  const key = selectedKeys.value[0] ?? ''
  if (key.startsWith('p:')) {
    selectedPointId.value = Number(key.slice(2))
    selectedSubject.value = null
  } else if (key.startsWith('s:')) {
    selectedPointId.value = null
    selectedSubject.value = key.slice(2)
  } else {
    selectedPointId.value = null
    selectedSubject.value = null
  }
}

function resetFilter(): void {
  selectedKeys.value = []
  selectedPointId.value = null
  selectedSubject.value = null
}

/** 把当前筛选状态写入 URL query（默认值不写入，保持地址干净）。 */
function syncQuery(): void {
  const next: Record<string, string> = {}
  if (keyword.value.trim()) next.keyword = keyword.value.trim()
  if (publishedOnly.value) next.published = '1'
  if (selectedPointId.value !== null) next.point = String(selectedPointId.value)
  else if (selectedSubject.value !== null) next.subject = selectedSubject.value
  const current = JSON.stringify(
    Object.fromEntries(Object.entries(route.query).map(([key, value]) => [key, String(value)])),
  )
  if (JSON.stringify(next) !== current) void router.replace({ query: next })
}

/** 从 URL query 读回筛选状态，非法值回退到默认值。 */
function readQuery(): void {
  const source = route.query
  const text = (key: string): string => (typeof source[key] === 'string' ? String(source[key]) : '')
  const rawPoint = Number(text('point'))
  const rawSubject = text('subject')
  keyword.value = text('keyword')
  publishedOnly.value = text('published') === '1'
  pendingPointId = Number.isFinite(rawPoint) && rawPoint > 0 ? Math.floor(rawPoint) : null
  pendingSubject = rawSubject === '' ? null : rawSubject
}

/** 数据加载完成后把 URL 中的考点选择还原到知识树上；无效值直接忽略。 */
function applySelection(): void {
  const pointId = pendingPointId
  if (pointId !== null) {
    pendingPointId = null
    pendingSubject = null
    if (!pointById.value.has(pointId)) return
    selectedPointId.value = pointId
    selectedSubject.value = null
    selectedKeys.value = [`p:${pointId}`]
    return
  }
  const subject = pendingSubject
  if (subject === null) return
  pendingSubject = null
  const exists = points.value.some((point) => ((point.subject ?? '').trim() || '未分类') === subject)
  if (!exists) return
  selectedPointId.value = null
  selectedSubject.value = subject
  selectedKeys.value = [`s:${subject}`]
}

// 在挂载前完成恢复，保证返回列表时筛选条件与地址栏一致。
readQuery()

watch(
  () => [keyword.value, publishedOnly.value, selectedPointId.value, selectedSubject.value],
  () => {
    syncQuery()
  },
)

function openCard(card: KnowledgeCard): void {
  void router.push({ name: 'knowledge-detail', params: { id: card.id } })
}

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const [pointList, cardList, relationList] = await Promise.all([
      knowledgeApi.listPoints(),
      knowledgeApi.listCards(),
      knowledgeApi.listRelations(),
    ])
    points.value = pointList
    cards.value = cardList
    relations.value = relationList
  } catch (err) {
    error.value = err instanceof ApiError ? err.message : '加载知识库失败'
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  await load()
  applySelection()
  // 规范化地址：非法参数会被清掉，默认值不会写回。
  syncQuery()
})
</script>

<template>
  <div>
    <PageHeader title="知识库" subtitle="按考点浏览知识卡片，点击卡片查看完整内容">
      <template #extra>
        <div class="flex items-center gap-2 text-xs text-muted">
          <span>只看已发布</span>
          <NSwitch v-model:value="publishedOnly" size="small" />
        </div>
      </template>
    </PageHeader>

    <div class="mb-4 grid gap-4 sm:grid-cols-3">
      <StatCard label="考点数" :value="points.length" hint="知识树节点" />
      <StatCard label="知识卡数" :value="cards.length" hint="含草稿与待审核" tone="success" />
      <StatCard label="关联关系数" :value="relations.length" hint="考点/题目之间的关联" tone="warning" />
    </div>

    <LoadingState v-if="loading" />
    <ErrorState v-else-if="error" :message="error" @retry="load" />
    <EmptyState
      v-else-if="!initialized"
      message="知识库尚未初始化，请管理员执行同步与蒸馏"
    />

    <div v-else class="grid gap-4 lg:grid-cols-[16rem_1fr]">
      <aside class="h-fit rounded border border-border bg-card p-3 shadow-card">
        <NInput v-model:value="keyword" size="small" clearable placeholder="搜索考点名称" />
        <p class="mt-2 text-xs text-muted">按学科 / 考点分层</p>
        <NTree
          class="mt-2 max-h-[60vh] overflow-auto"
          block-line
          default-expand-all
          :data="treeData"
          :pattern="keyword.trim()"
          :selected-keys="selectedKeys"
          @update:selected-keys="onSelect"
        />
        <NButton v-if="selectedKeys.length > 0" class="mt-2" size="tiny" quaternary block @click="resetFilter">
          清除筛选
        </NButton>
      </aside>

      <section class="min-w-0">
        <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
          <p class="text-sm text-ink">
            当前：<span class="font-semibold">{{ filterLabel }}</span>
            <span class="ml-2 text-xs text-muted">共 {{ visibleCards.length }} 张卡片</span>
          </p>
          <span v-if="publishedOnly" class="text-xs text-muted">已过滤非发布状态</span>
        </div>

        <EmptyState v-if="visibleCards.length === 0" message="没有匹配的知识卡" />
        <div v-else class="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          <div
            v-for="card in visibleCards"
            :key="card.id"
            class="cursor-pointer overflow-hidden rounded-lg border border-border bg-card shadow-card transition-shadow hover:shadow-md"
            role="button"
            tabindex="0"
            @click="openCard(card)"
            @keydown.enter="openCard(card)"
          >
            <div class="flex items-center justify-between gap-2 border-b border-border px-4 py-2">
              <span class="truncate text-xs text-muted">考点：{{ pointName(card) }}</span>
              <div class="flex shrink-0 items-center gap-1.5">
                <NTag size="small" :type="statusType(card.status)">{{ statusLabel(card.status) }}</NTag>
                <NTag size="small" round :bordered="false">v{{ card.version }}</NTag>
              </div>
            </div>
            <KnowledgeCardItem :card="card" class="!rounded-none !border-0 !shadow-none" />
          </div>
        </div>
      </section>
    </div>
  </div>
</template>
