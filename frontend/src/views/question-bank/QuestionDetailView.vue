<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NAlert, NButton, NCollapse, NCollapseItem, NImage, NModal, NTag, useMessage } from 'naive-ui'
import PageHeader from '@/components/common/PageHeader.vue'
import DataCard from '@/components/common/DataCard.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import LoadingState from '@/components/common/LoadingState.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import * as questionsApi from '@/api/questions'
import * as knowledgeApi from '@/api/knowledge'
import * as dashboardApi from '@/api/dashboard'
import * as practiceApi from '@/api/practice'
import { ApiError, api } from '@/api'
import type { KnowledgeRelation, Question } from '@/types/api'
import { difficultyLabel } from '@/utils/constants'

const route = useRoute()
const router = useRouter()
const message = useMessage()

const qid = computed(() => String(route.params.qid ?? ''))
const question = ref<Question | null>(null)
const relations = ref<KnowledgeRelation[]>([])
const loading = ref(true)
const error = ref('')
const selected = ref<string | null>(null)
const showAnswer = ref(false)
const favorited = ref(false)
const starting = ref(false)
const addingWrong = ref(false)
const previewImage = ref<string | null>(null)

function tone(value: string | null | undefined): 'success' | 'warning' | 'error' {
  if (value === 'easy') return 'success'
  if (value === 'hard') return 'error'
  return 'warning'
}

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const found = await questionsApi.getFromList(qid.value)
    if (!found) {
      question.value = null
      error.value = '题目不存在或已归档'
      return
    }
    question.value = found
    const relationList = await knowledgeApi.listRelations(found.id)
    relations.value = relationList
  } catch (err) {
    question.value = null
    error.value = err instanceof ApiError ? err.message : '题目加载失败'
  } finally {
    loading.value = false
  }
}

async function startPractice(): Promise<void> {
  if (!question.value) return
  starting.value = true
  try {
    const session = await practiceApi.start({
      mode: 'practice',
      qid: question.value.qid,
      limit: 1,
    })
    await router.push({ name: 'practice-session', params: { sessionId: session.id } })
  } catch (err) {
    message.error(err instanceof ApiError ? err.message : '创建练习失败')
  } finally {
    starting.value = false
  }
}

async function toggleFavorite(): Promise<void> {
  if (!question.value) return
  if (favorited.value) {
    message.info('该题已在收藏夹中')
    return
  }
  try {
    await dashboardApi.addFavorite(question.value.id)
    favorited.value = true
    message.success('已加入收藏夹')
  } catch (err) {
    message.error(err instanceof ApiError ? err.message : '收藏失败')
  }
}

async function addToWrongBook(): Promise<void> {
  if (!question.value) return
  addingWrong.value = true
  try {
    await api.post('/wrong-questions', {
      question_id: question.value.id,
      reason: 'manual',
    })
    message.success('已加入错题本')
  } catch (err) {
    message.error(err instanceof ApiError ? err.message : '加入错题本失败')
  } finally {
    addingWrong.value = false
  }
}

function backToBank(): void {
  void router.push({ name: 'question-bank' })
}

function goKnowledge(): void {
  void router.push({ name: 'knowledge' })
}

onMounted(load)
</script>

<template>
  <div>
    <PageHeader title="题目详情" subtitle="查看题干、选项与解析，可直接开始单题练习">
      <template #extra>
        <NButton secondary @click="backToBank">返回题库</NButton>
      </template>
    </PageHeader>

    <LoadingState v-if="loading" message="正在加载题目…" />
    <ErrorState v-else-if="error" :message="error" @retry="load" />

    <div v-else-if="question" class="grid grid-cols-12 gap-4">
      <section class="col-span-12 lg:col-span-8">
        <DataCard>
          <div class="flex flex-wrap items-center gap-2 border-b border-border pb-3">
            <NTag size="small" :bordered="false" type="info">{{ question.qid }}</NTag>
            <NTag size="small" :bordered="false">{{ question.module ?? '未分类' }}</NTag>
            <NTag size="small" :bordered="false">{{ question.second_level ?? '—' }}</NTag>
            <NTag size="small" :bordered="false" :type="tone(question.difficulty)">
              {{ difficultyLabel(question.difficulty) }}
            </NTag>
            <NTag size="small" :bordered="false" type="success">{{ question.status ?? 'active' }}</NTag>
            <span class="ml-auto text-xs text-muted">来源：{{ question.source ?? '—' }}</span>
          </div>

          <NCollapse v-if="question.material" class="my-4">
            <NCollapseItem title="材料（点击展开）" name="material">
              <p class="whitespace-pre-line text-sm leading-6 text-ink">{{ question.material }}</p>
            </NCollapseItem>
          </NCollapse>

          <p class="whitespace-pre-line text-[15px] leading-7 text-ink">{{ question.stem }}</p>

          <div v-if="question.images && question.images.length" class="mt-4 space-y-2">
            <img
              v-for="(image, index) in question.images"
              :key="index"
              :src="image"
              alt="题目图片"
              class="max-h-72 cursor-zoom-in rounded border border-border"
              @click="previewImage = image"
            />
          </div>

          <ul class="mt-5 space-y-2">
            <li
              v-for="(content, key) in question.options"
              :key="key"
              class="flex items-start gap-3 rounded-sm border px-3 py-2.5 text-sm transition-colors"
              :class="[
                showAnswer
                  ? key === question.answer
                    ? 'border-success bg-emerald-50'
                    : selected === key
                      ? 'border-error bg-red-50'
                      : 'border-border'
                  : selected === key
                    ? 'border-brand bg-brand-light'
                    : 'border-border hover:bg-slate-50',
                showAnswer ? '' : 'cursor-pointer',
              ]"
              @click="!showAnswer && (selected = String(key))"
            >
              <span class="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-sm bg-slate-100 text-xs font-bold text-ink">
                {{ key }}
              </span>
              <span class="whitespace-pre-line leading-6 text-ink">{{ content }}</span>
            </li>
          </ul>

          <div v-if="showAnswer" class="mt-5 rounded-sm border border-border bg-slate-50 p-4">
            <p class="text-sm font-semibold text-ink">正确答案：{{ question.answer ?? '—' }}</p>
            <p class="mt-2 whitespace-pre-line text-sm leading-6 text-muted">
              {{ question.explanation ?? '暂无解析' }}
            </p>
          </div>

          <div class="mt-5 flex flex-wrap gap-2 border-t border-border pt-4">
            <NButton type="primary" :loading="starting" @click="startPractice">提交并开始练习</NButton>
            <NButton secondary @click="showAnswer = !showAnswer">
              {{ showAnswer ? '隐藏答案' : '直接看答案' }}
            </NButton>
            <NButton secondary :loading="favorited" @click="toggleFavorite">收藏</NButton>
            <NButton secondary :loading="addingWrong" @click="addToWrongBook">加入错题本</NButton>
          </div>
        </DataCard>
      </section>

      <aside class="col-span-12 lg:col-span-4">
        <DataCard>
          <h2 class="border-b border-border px-4 py-3 text-sm font-semibold text-ink">知识关联</h2>
          <div class="px-4 py-3">
            <ul v-if="relations.length > 0" class="space-y-2 text-sm">
              <li v-for="relation in relations" :key="relation.id" class="flex items-center justify-between gap-2">
                <span class="truncate text-ink">{{ relation.relation_type }}</span>
                <NTag size="small" :bordered="false" type="info">
                  权重 {{ relation.weight ?? 1 }}
                </NTag>
              </li>
            </ul>
            <template v-else>
              <EmptyState message="该题暂无关联知识点" />
              <div class="flex justify-center">
                <NButton size="small" secondary type="primary" @click="goKnowledge">去知识库看看</NButton>
              </div>
            </template>
          </div>
        </DataCard>

        <div class="mt-4">
          <NAlert type="info" :show-icon="true">
            答题记录、错题记录与收藏记录在题库更新时保持不变，只增不改。
          </NAlert>
        </div>
      </aside>
    </div>

    <NModal :show="previewImage !== null" @update:show="(value: boolean) => !value && (previewImage = null)">
      <div class="max-h-[80vh] overflow-auto">
        <img v-if="previewImage" :src="previewImage" alt="题目图片" class="w-full" />
      </div>
    </NModal>
  </div>
</template>
