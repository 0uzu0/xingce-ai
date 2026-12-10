<script setup lang="ts">
import { ref } from 'vue'
import { NButton, NCard, NInput, NSpace, useMessage } from 'naive-ui'
import { api, ApiError } from '@/api'
import PageHeader from '@/components/PageHeader.vue'

interface TutorMessage {
  role: 'user' | 'assistant'
  content: string
}

interface TutorResponse {
  answer?: string
  reply?: string
  content?: string
  message?: string
}

const message = useMessage()
const question = ref('')
const sending = ref(false)
const error = ref('')
const messages = ref<TutorMessage[]>([])

async function send() {
  const text = question.value.trim()
  if (!text) {
    message.warning('请输入你的问题')
    return
  }
  sending.value = true
  error.value = ''
  messages.value.push({ role: 'user', content: text })
  question.value = ''
  try {
    const result = await api.post<TutorResponse | string>('/ai/tutor', { question: text })
    const reply =
      typeof result === 'string'
        ? result
        : result.answer || result.reply || result.content || result.message || ''
    messages.value.push({
      role: 'assistant',
      content: reply || '服务端未返回回答内容。',
    })
  } catch (e) {
    const err = e instanceof ApiError ? e.message : 'AI 辅导请求失败'
    error.value = err
    message.error(err)
    messages.value.push({ role: 'assistant', content: `请求失败：${err}` })
  } finally {
    sending.value = false
  }
}

function clear() {
  messages.value = []
  error.value = ''
}
</script>

<template>
  <div class="min-w-0">
    <PageHeader label="AI 辅导" description="向服务端 AI 辅导助手提问，回答内容由接口实时返回。" />
    <n-card class="flex min-h-[520px] flex-col rounded-xl shadow-card">
      <div class="mb-4 flex items-center justify-between gap-2">
        <span class="text-sm font-medium text-ink">对话记录</span>
        <n-button size="tiny" quaternary :disabled="messages.length === 0" @click="clear">清空</n-button>
      </div>
      <div class="min-h-0 flex-1 space-y-3 overflow-y-auto rounded-lg bg-slate-50 p-3 sm:p-4" style="max-height: 55vh">
        <div v-for="(msg, index) in messages" :key="index" class="flex" :class="msg.role === 'user' ? 'justify-end' : 'justify-start'">
          <div
            class="max-w-[85%] break-words rounded-xl px-4 py-2.5 text-sm leading-6 sm:max-w-[70%]"
            :class="msg.role === 'user' ? 'bg-brand text-white' : 'bg-white text-ink shadow-sm'"
          >
            {{ msg.content }}
          </div>
        </div>
        <div v-if="messages.length === 0" class="py-16 text-center text-sm text-muted">
          暂无对话，输入问题开始向 AI 辅导提问。
        </div>
      </div>
      <div v-if="error" class="mt-3 rounded-lg bg-red-50 p-3 text-xs text-red-600">{{ error }}</div>
      <n-space vertical class="mt-4" :size="12">
        <n-input
          v-model:value="question"
          type="textarea"
          :autosize="{ minRows: 2, maxRows: 5 }"
          placeholder="例如：如何快速解资料分析中的增长率问题？"
          :disabled="sending"
          @keydown.ctrl.enter="send"
        />
        <div class="flex justify-end">
          <n-button type="primary" :loading="sending" @click="send">发送</n-button>
        </div>
      </n-space>
    </n-card>
  </div>
</template>
