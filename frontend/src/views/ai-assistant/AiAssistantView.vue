<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NButton, NInput, NInputNumber, NSelect, NTag, useMessage } from 'naive-ui'
import { aiApi } from '@/api/ai'
import type { TutorCitation } from '@/types/api'
import PageHeader from '@/components/common/PageHeader.vue'
import DataCard from '@/components/common/DataCard.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import {
  buildAnswerSections,
  citationLink,
  modelLabel,
  sourceLabel,
} from '@/utils/answerSections'
import { DIFFICULTIES, MODULES } from '@/utils/constants'

interface ChatMessage {
  id: number
  role: 'user' | 'assistant'
  content: string
  source?: string | null
  local?: boolean
  model?: string | null
  citations?: TutorCitation[]
  sections?: Awaited<ReturnType<typeof aiApi.ask>>['sections']
  question_version_id?: number | null
  card_version?: number | null
  failed?: boolean
}

const router = useRouter()
const route = useRoute()
const message = useMessage()
const messages = ref<ChatMessage[]>([])
const input = ref('')
const questionId = ref<number | null>(null)
const questionVersionId = ref<number | null>(null)
const module = ref<string | null>(null)
const localFallback = ref(false)
const sending = ref(false)
let nextId = 1

const modules = computed(() => MODULES.map((item) => ({ label: item, value: item })))

function sectionList(content: string, sections: ChatMessage['sections']): ReturnType<typeof buildAnswerSections> {
  return buildAnswerSections(content, sections ?? null)
}

async function send(): Promise<void> {
  const text = input.value.trim()
  if (!text || sending.value) return
  const id = nextId++
  messages.value.push({ id, role: 'user', content: text })
  input.value = ''
  sending.value = true
  try {
    const reply = await aiApi.chat({
      question: text,
      question_id: questionId.value ?? undefined,
      question_version_id: questionVersionId.value ?? undefined,
      module: module.value ?? undefined,
      local_fallback: localFallback.value,
    })
    messages.value.push({
      id: nextId++,
      role: 'assistant',
      content: reply.answer ?? '',
      source: reply.source ?? '',
      local: Boolean(reply.local),
      model: reply.model,
      citations: reply.citations,
      sections: reply.sections,
      question_version_id: reply.question_version_id,
      card_version: reply.card_version,
    })
  } catch (e) {
    messages.value.push({
      id: nextId++,
      role: 'assistant',
      content: e instanceof Error ? e.message : '请求失败，请稍后重试',
      failed: true,
    })
  } finally {
    sending.value = false
  }
}

async function openLink(item: TutorCitation): Promise<void> {
  const link = citationLink(item)
  if (link.route) await router.push(link.route)
  else if (item.url || item.href) window.open(item.url || item.href || '', '_blank', 'noopener')
  else message.info('该来源未提供可跳转地址')
}

function clear(): void {
  messages.value = []
}

/** 消费来自练习页/知识卡页跳转携带的 ?q=（预填提问）与 ?qid=（关联题目）。 */
function applyEntryQuery(): void {
  const q = route.query.q
  if (typeof q === 'string' && q.trim() !== '' && input.value.trim() === '') {
    input.value = q
  }
  const qid = route.query.qid
  if (typeof qid === 'string' && qid.trim() !== '' && questionId.value === null) {
    const parsed = Number(qid)
    if (Number.isInteger(parsed) && parsed > 0) questionId.value = parsed
  }
}

onMounted(applyEntryQuery)
</script>

<template>
  <div class="min-w-0">
    <PageHeader title="AI 助手" subtitle="九段讲题结构展示；官方内容、AI本地与模型来源严格区分">
      <template #extra>
        <n-button size="small" secondary :disabled="!messages.length" @click="clear">清空对话</n-button>
      </template>
    </PageHeader>

    <div class="grid grid-cols-12 gap-4">
      <div class="col-span-12 lg:col-span-3">
        <DataCard>
          <div class="space-y-4 p-4">
            <div>
              <label class="mb-1 block text-xs text-muted">题目 ID（可选）</label>
              <n-input-number v-model:value="questionId" :min="1" clearable placeholder="用于题目引用" class="w-full" />
            </div>
            <div>
              <label class="mb-1 block text-xs text-muted">题目版本 ID（可选）</label>
              <n-input-number
                v-model:value="questionVersionId"
                :min="1"
                clearable
                placeholder="用于版本标注"
                class="w-full"
              />
            </div>
            <div>
              <label class="mb-1 block text-xs text-muted">模块（可选）</label>
              <n-select v-model:value="module" :options="modules" clearable placeholder="不限模块" />
            </div>
            <label class="flex items-center gap-2 text-sm text-ink">
              <input v-model="localFallback" type="checkbox" class="accent-primary" />
              启用 AI 本地规则兜底（会标注为 AI本地）
            </label>
            <p class="text-xs leading-relaxed text-muted">
              AI 生成内容不会标记为真题；所有引用按题目或知识卡分别跳转。
            </p>
          </div>
        </DataCard>
      </div>

      <div class="col-span-12 lg:col-span-9">
        <DataCard>
          <div class="flex h-[calc(100vh-15rem)] min-h-[28rem] flex-col">
            <div class="flex-1 space-y-4 overflow-y-auto p-4">
              <empty-state v-if="!messages.length" message="输入问题开始对话，例如：帮我讲讲这道资料分析题" />

              <div
                v-for="item in messages"
                :key="item.id"
                class="max-w-[92%] rounded-lg px-3.5 py-2.5 text-sm"
                :class="item.role === 'user' ? 'ml-auto bg-primary text-white' : 'bg-muted-bg text-ink'"
              >
                <template v-if="item.role === 'assistant' && !item.failed">
                  <div class="mb-2 flex flex-wrap items-center gap-2">
                    <n-tag size="tiny" :bordered="false" :type="item.local ? 'warning' : 'info'">
                      {{ sourceLabel(item.source ?? '', item.local) }}
                    </n-tag>
                    <n-tag size="tiny" :bordered="false">{{ modelLabel(item.model ?? '', item.local) }}</n-tag>
                    <n-tag v-if="item.question_version_id" size="tiny" :bordered="false">
                      题目版本 {{ item.question_version_id }}
                    </n-tag>
                    <n-tag v-if="item.card_version" size="tiny" :bordered="false">
                      知识卡版本 {{ item.card_version }}
                    </n-tag>
                  </div>
                  <div class="space-y-2">
                    <div
                      v-for="section in sectionList(item.content, item.sections)"
                      :key="`${item.id}-${section.index}`"
                      class="rounded border border-border bg-card p-2.5"
                    >
                      <p class="text-xs font-semibold text-primary">
                        第 {{ (section.index ?? 0) + 1 }} 段 · {{ section.title }}
                      </p>
                      <p class="mt-1 whitespace-pre-line leading-relaxed">{{ section.content }}</p>
                    </div>
                  </div>
                  <div v-if="item.citations?.length" class="mt-2 flex flex-wrap gap-1.5">
                    <n-button
                      v-for="(citation, index) in item.citations"
                      :key="index"
                      size="tiny"
                      secondary
                      @click="openLink(citation)"
                    >
                      {{ citationLink(citation).label }}
                    </n-button>
                  </div>
                </template>
                <template v-else>
                  <p class="whitespace-pre-line leading-relaxed">{{ item.content }}</p>
                </template>
              </div>
            </div>

            <div class="border-t border-border p-3">
              <div class="flex items-end gap-2">
                <n-input
                  v-model:value="input"
                  type="textarea"
                  :autosize="{ minRows: 1, maxRows: 4 }"
                  placeholder="输入问题后回车发送，Shift+Enter 换行"
                  @keydown.enter.exact.prevent="send"
                />
                <n-button type="primary" :loading="sending" :disabled="!input.trim()" @click="send">
                  发送
                </n-button>
              </div>
            </div>
          </div>
        </DataCard>
      </div>
    </div>
  </div>
</template>
