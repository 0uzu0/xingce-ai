import { getCurrentInstance, onUnmounted, ref, type Ref } from 'vue'

function getInitialOnline(): boolean {
  if (typeof navigator !== 'undefined' && typeof navigator.onLine === 'boolean') {
    return navigator.onLine
  }
  return true
}

/**
 * 网络在线状态：ref<boolean>，监听 window 的 online/offline 事件。
 * SSR 安全（无 window 时返回恒为 true 的 ref 且不挂监听）。
 * 在组件 setup 中使用时自动在卸载时移除监听。
 */
export function useOnlineStatus(): Ref<boolean> {
  const isOnline = ref<boolean>(getInitialOnline())

  if (typeof window === 'undefined') return isOnline

  const setOnline = (): void => {
    isOnline.value = true
  }
  const setOffline = (): void => {
    isOnline.value = false
  }

  window.addEventListener('online', setOnline)
  window.addEventListener('offline', setOffline)

  if (getCurrentInstance() !== null) {
    onUnmounted(() => {
      window.removeEventListener('online', setOnline)
      window.removeEventListener('offline', setOffline)
    })
  }

  return isOnline
}
