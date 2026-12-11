<script setup lang="ts">
import { computed, h, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  NAlert,
  NButton,
  NDataTable,
  NForm,
  NFormItem,
  NInput,
  NInputNumber,
  NModal,
  NSelect,
  useMessage,
  type DataTableColumns,
} from 'naive-ui'
import * as knowledgeApi from '@/api/knowledge'
import { ApiError } from '@/api'
import type { KnowledgePoint } from '@/types/api'
import PageHeader from '@/components/common/PageHeader.vue'
import DataCard from '@/components/common/DataCard.vue'
import SearchBar from '@/components/common/SearchBar.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import LoadingState from '@/components/common/LoadingState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import { MODULES } from '@/utils/constants'
import { formatNumber } from '@/utils/format'

interface TreeNode {
  point: KnowledgePoint
  depth: number
  parentName: string
}

interface PointRow {
  id: number
  name: string
  level: number
  depth: number
  subject: string
  parentName: string
  description: string
}

interface CreateForm {
  name: string
  subject: string | null
  level: number | null
  parent_id: number | null
  description: string
}

const router = useRouter()
const message = useMessage()

const points = ref<KnowledgePoint[]>([])
const loading = ref(true)
const error = ref('')

const search = ref('')
const subjectFilter = ref<string>('all')
const levelFilter = ref<string>('all')

const showCreate = ref(false)
const submitting = ref(false)
const formError = ref('')
const form = reactive<CreateForm>({ name: '', subject: null, level: 1, parent_id: null, description: '' })

const subjectOptions = computed(() => {
  const values = new Set<string>()
  points.value.forEach((point) => {
    if (point.subject) values.add(point.subject)
  })
  return [
    { label: '全部学科', value: 'all' },
    ...Array.from(values)
      .sort((a, b) => a.localeCompare(b, 'zh-CN'))
      .map((value) => ({ label: value, value })),
  ]
})

const levelOptions = [
  { label: '全部层级', value: 'all' },
  { label: 'L1 根节点', value: '1' },
  { label: 'L2 二级考点', value: '2' },
  { label: 'L3 三级考点', value: '3' },
]

const moduleOptions = MODULES.map((value) => ({ label: value, value }))

/** 按 parent_id 构建树并做 DFS 扁平化；孤儿节点/环按根节点兜底，保证不丢数据。 */
const orderedNodes = computed<TreeNode[]>(() => {
  const byId = new Map<number, KnowledgePoint>()
  points.value.forEach((point) => byId.set(point.id, point))

  const childrenOf = new Map<number, KnowledgePoint[]>()
  const roots: KnowledgePoint[] = []
  points.value.forEach((point) => {
    const parentId = point.parent_id ?? null
    if (parentId === null || parentId === point.id || !byId.has(parentId)) {
      roots.push(point)
      return
    }
    const siblings = childrenOf.get(parentId) ?? []
    siblings.push(point)
    childrenOf.set(parentId, siblings)
  })

  const result: TreeNode[] = []
  const visited = new Set<number>()
  const walk = (point: KnowledgePoint, depth: number, parentName: string) => {
    if (visited.has(point.id)) return
    visited.add(point.id)
    result.push({ point, depth, parentName })
    const children = (childrenOf.get(point.id) ?? []).slice().sort((a, b) => a.id - b.id)
    children.forEach((child) => walk(child, depth + 1, point.name))
  }

  roots
    .slice()
    .sort((a, b) => a.id - b.id)
    .forEach((root) => walk(root, 1, '—'))
  points.value
    .filter((point) => !visited.has(point.id))
    .sort((a, b) => a.id - b.id)
    .forEach((point) => walk(point, 1, '—'))

  return result
})

const filteredNodes = computed(() => {
  const keyword = search.value.trim().toLowerCase()
  return orderedNodes.value.filter(({ point }) => {
    if (subjectFilter.value !== 'all' && (point.subject ?? '') !== subjectFilter.value) return false
    if (levelFilter.value !== 'all' && String(point.level) !== levelFilter.value) return false
    if (!keyword) return true
    return point.name.toLowerCase().includes(keyword) || (point.description ?? '').toLowerCase().includes(keyword)
  })
})

const rows = computed<PointRow[]>(() =>
  filteredNodes.value.map(({ point, depth, parentName }) => ({
    id: point.id,
    name: point.name,
    level: point.level,
    depth,
    subject: point.subject ?? '',
    parentName,
    description: point.description ?? '',
  })),
)

const parentOptions = computed(() =>
  orderedNodes.value.map(({ point, depth }) => ({
    label: `${'　'.repeat(Math.max(0, depth - 1))}${point.name}（#${point.id}）`,
    value: point.id,
  })),
)

const columns: DataTableColumns<PointRow> = [
  { title: 'ID', key: 'id', width: 70 },
  {
    title: '名称',
    key: 'name',
    minWidth: 220,
    render: (row) =>
      h(
        'span',
        { style: { paddingLeft: `${row.depth * 16}px`, display: 'inline-block' } },
        row.name,
      ),
  },
  {
    title: '层级',
    key: 'level',
    width: 80,
    render: (row) => `L${row.level}`,
  },
  {
    title: '学科',
    key: 'subject',
    width: 140,
    render: (row) => row.subject || '—',
  },
  {
    title: '父节点',
    key: 'parentName',
    width: 170,
    ellipsis: { tooltip: true },
    render: (row) => row.parentName,
  },
  {
    title: '描述',
    key: 'description',
    minWidth: 240,
    ellipsis: { tooltip: true },
    render: (row) => row.description || '—',
  },
]

async function loadPoints() {
  loading.value = true
  error.value = ''
  try {
    points.value = await knowledgeApi.listPoints()
  } catch (e) {
    points.value = []
    error.value = e instanceof ApiError ? e.message : '加载考点失败'
  } finally {
    loading.value = false
  }
}

function openCreate() {
  formError.value = ''
  form.name = ''
  form.subject = null
  form.level = 1
  form.parent_id = null
  form.description = ''
  showCreate.value = true
}

async function submitCreate() {
  const name = form.name.trim()
  if (!name) {
    formError.value = '请填写考点名称'
    return
  }
  if (form.level !== null && (form.level < 1 || form.level > 3)) {
    formError.value = '层级需在 1–3 之间'
    return
  }
  submitting.value = true
  formError.value = ''
  try {
    await knowledgeApi.createPoint({
      name,
      subject: form.subject ?? undefined,
      level: form.level ?? undefined,
      parent_id: form.parent_id,
      description: form.description.trim() || undefined,
    })
    message.success('考点创建成功')
    showCreate.value = false
    await loadPoints()
  } catch (e) {
    const text = e instanceof ApiError ? e.message : '创建考点失败'
    formError.value = text
    message.error(text)
  } finally {
    submitting.value = false
  }
}

onMounted(() => {
  void loadPoints()
})
</script>

<template>
  <div class="min-w-0">
    <PageHeader title="考点管理" subtitle="维护考点层级树，供知识卡与题目关联使用">
      <template #extra>
        <n-button size="small" secondary :loading="loading" @click="loadPoints">刷新</n-button>
        <n-button size="small" type="primary" @click="openCreate">新建考点</n-button>
      </template>
    </PageHeader>

    <n-alert type="info" :bordered="false" class="mb-4">
      考点由题库同步与 AI 蒸馏生成；人工可补充、修正层级结构。
    </n-alert>

    <DataCard>
      <div class="flex flex-wrap items-center gap-2 border-b border-border p-4">
        <SearchBar v-model="search" placeholder="搜索考点名称 / 描述…" />
        <n-select v-model:value="subjectFilter" :options="subjectOptions" size="small" class="!w-44" />
        <n-select v-model:value="levelFilter" :options="levelOptions" size="small" class="!w-36" />
        <span class="ml-auto text-xs text-muted">
          共 {{ formatNumber(points.length) }} 个考点<template v-if="search || subjectFilter !== 'all' || levelFilter !== 'all'">
            ，筛选命中 {{ formatNumber(rows.length) }} 个</template>
        </span>
      </div>

      <div class="p-4">
        <loading-state v-if="loading" message="正在加载考点…" />
        <error-state v-else-if="error" :message="error" @retry="loadPoints" />
        <template v-else-if="rows.length > 0">
          <n-data-table
            :columns="columns"
            :data="rows"
            :row-key="(row: PointRow) => row.id"
            :bordered="false"
            size="small"
          />
        </template>
        <div v-else class="flex flex-col items-center gap-3">
          <empty-state
            :message="points.length > 0 ? '当前筛选条件下暂无考点' : '暂无考点，请先执行题库同步与 AI 蒸馏'"
          />
          <n-button v-if="points.length === 0" size="small" type="primary" @click="router.push({ name: 'admin-sync' })">
            前往题库同步
          </n-button>
        </div>
      </div>
    </DataCard>

    <n-modal v-model:show="showCreate" preset="card" title="新建考点" class="w-[min(560px,92vw)]">
      <n-form label-placement="top">
        <n-form-item label="名称" required>
          <n-input v-model:value="form.name" placeholder="例如：逻辑判断-翻译推理" maxlength="100" />
        </n-form-item>
        <n-form-item label="学科">
          <n-select v-model:value="form.subject" :options="moduleOptions" placeholder="选择学科" clearable />
        </n-form-item>
        <n-form-item label="层级">
          <n-input-number v-model:value="form.level" :min="1" :max="3" class="w-full" />
        </n-form-item>
        <n-form-item label="父节点">
          <n-select
            v-model:value="form.parent_id"
            :options="parentOptions"
            placeholder="留空则为根节点"
            clearable
            filterable
          />
        </n-form-item>
        <n-form-item label="描述">
          <n-input
            v-model:value="form.description"
            type="textarea"
            :rows="3"
            placeholder="考点说明（可选）"
          />
        </n-form-item>
        <n-alert v-if="formError" type="error" :bordered="false" class="mb-3">{{ formError }}</n-alert>
        <div class="flex justify-end gap-2">
          <n-button secondary :disabled="submitting" @click="showCreate = false">取消</n-button>
          <n-button type="primary" :loading="submitting" @click="submitCreate">提交</n-button>
        </div>
      </n-form>
    </n-modal>
  </div>
</template>
