<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  NAlert,
  NButton,
  NForm,
  NFormItem,
  NInput,
  NTabPane,
  NTabs,
  useMessage,
  type FormInst,
  type FormRules,
} from 'naive-ui'
import { ApiError } from '@/api'
import { useUserStore } from '@/stores/user'

type Mode = 'login' | 'register'

const router = useRouter()
const route = useRoute()
const message = useMessage()
const userStore = useUserStore()

/** 演示账号提示只在开发环境渲染。 */
const isDev = import.meta.env.DEV

const mode = ref<Mode>('login')
const submitting = ref(false)
const registerError = ref('')

const loginFormRef = ref<FormInst | null>(null)
const registerFormRef = ref<FormInst | null>(null)

const loginForm = reactive({ email: '', password: '' })
const registerForm = reactive({ email: '', password: '', fullName: '' })

const loginRules: FormRules = {
  email: [
    { required: true, message: '请输入邮箱', trigger: ['input', 'blur'] },
    { type: 'email', message: '邮箱格式不正确', trigger: ['input', 'blur'] },
  ],
  password: [
    { required: true, message: '请输入密码', trigger: ['input', 'blur'] },
    { min: 6, message: '密码至少 6 位', trigger: ['input', 'blur'] },
  ],
}

const registerRules: FormRules = {
  email: [
    { required: true, message: '请输入邮箱', trigger: ['input', 'blur'] },
    { type: 'email', message: '邮箱格式不正确', trigger: ['input', 'blur'] },
  ],
  password: [
    { required: true, message: '请设置密码', trigger: ['input', 'blur'] },
    { min: 6, message: '密码至少 6 位', trigger: ['input', 'blur'] },
  ],
}

const busy = computed(() => submitting.value || userStore.loading)

const features = [
  { title: '智能题库 · 全真模考', desc: '按模块专项刷题，模考还原真实考试节奏。' },
  { title: '错题复盘 · 薄弱点定位', desc: '自动沉淀错题，统计报告指出该补哪一块。' },
  { title: '知识卡片 · 随时巩固', desc: '把高频考点拆成卡片，碎片时间也能复习。' },
]

async function validate(formRef: FormInst | null): Promise<boolean> {
  if (!formRef) return false
  try {
    await formRef.validate()
    return true
  } catch {
    return false
  }
}

function redirectTarget(): string | { name: string } {
  const redirect = route.query.redirect
  if (typeof redirect === 'string' && redirect.startsWith('/') && !redirect.startsWith('//')) {
    return redirect
  }
  return { name: 'dashboard' }
}

async function submitLogin() {
  if (busy.value) return
  submitting.value = true
  try {
    if (!(await validate(loginFormRef.value))) return
    const ok = await userStore.login(loginForm.email.trim(), loginForm.password)
    if (ok) {
      message.success('登录成功，欢迎回来')
      await router.replace(redirectTarget())
    }
  } finally {
    submitting.value = false
  }
}

async function submitRegister() {
  if (busy.value) return
  submitting.value = true
  registerError.value = ''
  try {
    if (!(await validate(registerFormRef.value))) return
    await userStore.register({
      email: registerForm.email.trim(),
      password: registerForm.password,
      full_name: registerForm.fullName.trim() || undefined,
    })
    message.success('注册成功，请登录')
    loginForm.email = registerForm.email.trim()
    loginForm.password = ''
    registerForm.password = ''
    mode.value = 'login'
  } catch (error) {
    registerError.value = error instanceof ApiError ? error.message : '注册失败，请稍后重试'
  } finally {
    submitting.value = false
  }
}

function switchMode(value: string | number) {
  mode.value = value === 'register' ? 'register' : 'login'
  registerError.value = ''
}
</script>

<template>
  <div class="min-h-screen bg-canvas lg:grid lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
    <!-- 左侧品牌区（移动端隐藏） -->
    <aside
      class="relative hidden overflow-hidden p-12 text-white lg:flex lg:flex-col lg:justify-between"
      style="background: linear-gradient(135deg, #2563eb 0%, #1d4ed8 100%)"
    >
      <div
        class="pointer-events-none absolute -right-24 -top-24 h-72 w-72 rounded-full bg-white/10"
        aria-hidden="true"
      />
      <div
        class="pointer-events-none absolute -bottom-32 -left-16 h-80 w-80 rounded-full bg-white/5"
        aria-hidden="true"
      />

      <div class="relative">
        <div class="flex items-center gap-3">
          <span
            class="flex h-11 w-11 items-center justify-center rounded-lg bg-white/15 text-lg font-bold"
            >行</span
          >
          <div>
            <p class="text-xl font-bold tracking-wide">行测智学</p>
            <p class="text-xs text-white/70">AI 驱动的行测备考平台</p>
          </div>
        </div>
        <h1 class="mt-12 max-w-md text-3xl font-bold leading-snug">
          把每一次练习，<br />都变成看得见的进步
        </h1>
        <p class="mt-4 max-w-md text-sm leading-relaxed text-white/80">
          题库、练习、模考、错题与知识卡片打通，用真实数据告诉你下一步该练什么。
        </p>
      </div>

      <ul class="relative mt-12 space-y-5">
        <li v-for="item in features" :key="item.title" class="flex gap-3">
          <span
            class="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-white/15 text-xs font-bold"
            aria-hidden="true"
            >✓</span
          >
          <div class="min-w-0">
            <p class="text-sm font-semibold">{{ item.title }}</p>
            <p class="mt-1 text-xs leading-relaxed text-white/70">{{ item.desc }}</p>
          </div>
        </li>
      </ul>

      <p class="relative mt-12 text-xs text-white/60">© 行测智学 · 备考路上，数据陪你走</p>
    </aside>

    <!-- 右侧表单区 -->
    <main class="flex min-h-screen items-center justify-center px-4 py-10 sm:px-8">
      <div class="w-full max-w-md">
        <div class="mb-6 flex items-center gap-3 lg:hidden">
          <span class="flex h-10 w-10 items-center justify-center rounded-lg bg-brand text-base font-bold text-white"
            >行</span
          >
          <div>
            <p class="text-lg font-bold text-ink">行测智学</p>
            <p class="text-xs text-muted">AI 驱动的行测备考平台</p>
          </div>
        </div>

        <section class="rounded-lg border border-border bg-card p-6 shadow-card sm:p-8">
          <h2 class="text-xl font-bold text-ink">
            {{ mode === 'login' ? '登录账号' : '创建账号' }}
          </h2>
          <p class="mt-1.5 text-sm text-muted">
            {{ mode === 'login' ? '继续你的备考进度' : '注册后即可开始刷题与模考' }}
          </p>

          <NTabs
            class="mt-5"
            type="segment"
            :value="mode"
            justify-content="space-evenly"
            @update:value="switchMode"
          >
            <NTabPane name="login" tab="登录">
              <NForm
                ref="loginFormRef"
                class="mt-4"
                :model="loginForm"
                :rules="loginRules"
                label-placement="top"
                :show-require-mark="false"
                @submit.prevent="submitLogin"
              >
                <NFormItem label="邮箱" path="email">
                  <NInput
                    v-model:value="loginForm.email"
                    placeholder="you@example.com"
                    autocomplete="username"
                    :input-props="{ type: 'email' }"
                  />
                </NFormItem>
                <NFormItem label="密码" path="password">
                  <NInput
                    v-model:value="loginForm.password"
                    type="password"
                    show-password-on="click"
                    placeholder="至少 6 位"
                    autocomplete="current-password"
                    @keyup.enter="submitLogin"
                  />
                </NFormItem>

                <NAlert v-if="userStore.error" class="mb-4" type="error" :bordered="false">
                  {{ userStore.error }}
                </NAlert>

                <NButton
                  class="w-full"
                  type="primary"
                  size="large"
                  :loading="busy"
                  :disabled="busy"
                  @click="submitLogin"
                >
                  登录
                </NButton>
              </NForm>
            </NTabPane>

            <NTabPane name="register" tab="注册">
              <NForm
                ref="registerFormRef"
                class="mt-4"
                :model="registerForm"
                :rules="registerRules"
                label-placement="top"
                :show-require-mark="false"
                @submit.prevent="submitRegister"
              >
                <NFormItem label="邮箱" path="email">
                  <NInput
                    v-model:value="registerForm.email"
                    placeholder="you@example.com"
                    autocomplete="username"
                    :input-props="{ type: 'email' }"
                  />
                </NFormItem>
                <NFormItem label="密码" path="password">
                  <NInput
                    v-model:value="registerForm.password"
                    type="password"
                    show-password-on="click"
                    placeholder="至少 6 位"
                    autocomplete="new-password"
                    @keyup.enter="submitRegister"
                  />
                </NFormItem>
                <NFormItem label="昵称（选填）" path="fullName">
                  <NInput
                    v-model:value="registerForm.fullName"
                    placeholder="展示在首页问候语中"
                    maxlength="32"
                    @keyup.enter="submitRegister"
                  />
                </NFormItem>

                <NAlert v-if="registerError" class="mb-4" type="error" :bordered="false">
                  {{ registerError }}
                </NAlert>

                <NButton
                  class="w-full"
                  type="primary"
                  size="large"
                  :loading="busy"
                  :disabled="busy"
                  @click="submitRegister"
                >
                  注册
                </NButton>
              </NForm>
            </NTabPane>
          </NTabs>

          <p v-if="isDev" class="mt-6 border-t border-border pt-4 text-center text-xs text-muted">
            开发环境可用种子账号 admin@example.com / admin123
          </p>
        </section>

        <p class="mt-4 text-center text-xs text-muted">
          登录即表示同意仅将数据用于本人学习统计
        </p>
      </div>
    </main>
  </div>
</template>
