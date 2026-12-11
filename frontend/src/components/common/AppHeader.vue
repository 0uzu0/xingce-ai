<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { NAvatar, NDropdown, type DropdownOption } from 'naive-ui'
import { PersonOutline } from '@vicons/ionicons5'
import { useUserStore } from '@/stores/user'

const props = withDefaults(defineProps<{ title?: string }>(), { title: '' })

const emit = defineEmits<{ (e: 'logout'): void }>()

const router = useRouter()
const userStore = useUserStore()

const displayTitle = computed(() => props.title || '行测智学')

const avatarLabel = computed(() => displayTitle.value.slice(0, 1))

const userOptions: DropdownOption[] = [
  { label: '个人中心', key: 'profile' },
  { type: 'divider', key: 'divider' },
  { label: '退出登录', key: 'logout' },
]

function onUserAction(key: string) {
  if (key === 'profile') {
    router.push({ name: 'profile' })
    return
  }
  if (key === 'logout') {
    void userStore.logout()
    emit('logout')
    router.push('/login')
  }
}
</script>

<template>
  <header class="flex h-16 w-full shrink-0 items-center justify-between border-b border-border bg-card px-4 sm:px-6">
    <div class="min-w-0">
      <h1 class="truncate text-base font-semibold text-ink sm:text-lg">{{ displayTitle }}</h1>
    </div>

    <div class="flex shrink-0 items-center">
      <n-dropdown
        trigger="click"
        :options="userOptions"
        @select="onUserAction"
      >
        <button class="flex items-center gap-2 rounded-sm px-1 py-1 transition-colors hover:bg-slate-50" aria-label="用户菜单">
          <n-avatar round :size="32" :style="{ background: 'var(--color-primary)' }">
            {{ avatarLabel }}
          </n-avatar>
          <n-icon class="text-muted" size="14"><PersonOutline /></n-icon>
        </button>
      </n-dropdown>
    </div>
  </header>
</template>
