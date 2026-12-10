<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { NButton, NCard, NForm, NFormItem, NInput, NTag, useMessage } from 'naive-ui'
import { api, ApiError, getToken } from '@/api'
import { useUserStore, type CurrentUser } from '@/stores/user'
import { useRouter } from 'vue-router'
import PageHeader from '@/components/PageHeader.vue'
import StatePanel from '@/components/StatePanel.vue'

const userStore = useUserStore()
const router = useRouter()
const message = useMessage()
const email = ref('')
const password = ref('')
const profile = ref<CurrentUser | null>(null)
const loading = ref(false)
const error = ref('')

const authenticated = computed(() => Boolean(getToken() || userStore.token))

async function login() {
  const emailTrim = email.value.trim()
  if (!emailTrim || !password.value) {
    message.warning('请输入邮箱和密码')
    return
  }
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(emailTrim)) {
    message.warning('请输入有效的邮箱地址')
    return
  }
  loading.value = true
  error.value = ''
  const ok = await userStore.login(emailTrim, password.value)
  loading.value = false
  if (ok) {
    profile.value = userStore.user
    message.success('登录成功')
    router.push('/')
  } else {
    error.value = userStore.error
    message.error(userStore.error || '登录失败')
  }
}

async function loadProfile() {
  if (!authenticated.value) return
  loading.value = true
  error.value = ''
  try {
    profile.value = userStore.user || await api.get<CurrentUser>('/auth/me')
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '加载个人信息失败'
  } finally {
    loading.value = false
  }
}

function logout() {
  userStore.logout()
  profile.value = null
  message.info('已退出登录')
}

onMounted(loadProfile)
</script>

<template>
  <div class="min-w-0">
    <PageHeader label="个人中心" description="登录以同步你的学习进度与个人资料。" />

    <n-card v-if="!authenticated" class="mx-auto max-w-md rounded-xl shadow-card">
      <n-form @submit.prevent="login">
        <n-form-item label="邮箱">
          <n-input v-model:value="email" placeholder="请输入邮箱" autocomplete="username" :input-props="{ inputmode: 'email' }" />
        </n-form-item>
        <n-form-item label="密码">
          <n-input v-model:value="password" type="password" placeholder="请输入密码" autocomplete="current-password" show-password-on="click" />
        </n-form-item>
        <div v-if="error" class="mb-3 break-words rounded-lg bg-red-50 p-3 text-xs text-red-600">{{ error }}</div>
        <div class="flex justify-end">
          <n-button type="primary" :loading="loading" attr-type="submit">登录</n-button>
        </div>
      </n-form>
      <p class="mt-4 text-xs text-muted">使用管理员邮箱登录（容器首次启动时由 XINGCE_ADMIN_EMAIL 创建）</p>
    </n-card>

    <n-card v-else class="mx-auto max-w-2xl rounded-xl shadow-card">
      <StatePanel :loading="loading" :error="error" :empty="!profile" empty-description="暂无个人信息">
        <div class="flex flex-wrap items-center gap-4">
          <span class="flex h-16 w-16 shrink-0 items-center justify-center rounded-full bg-blue-50 text-2xl font-bold text-brand">
            {{ (profile?.full_name || profile?.email || '?').slice(0, 1).toUpperCase() }}
          </span>
          <div class="min-w-0">
            <h2 class="truncate text-lg font-bold text-ink">{{ profile?.full_name || profile?.email || '用户' }}</h2>
            <p class="text-xs text-muted">{{ profile?.email ?? `ID: ${profile?.id ?? '—'}` }}</p>
            <n-tag v-if="profile?.role" size="small" type="success" class="mt-2">{{ profile.role }}</n-tag>
          </div>
        </div>
        <div class="mt-6 flex gap-2">
          <n-button secondary @click="router.push('/statistics')">查看学习统计</n-button>
          <n-button quaternary @click="logout">退出登录</n-button>
        </div>
      </StatePanel>
    </n-card>
  </div>
</template>
