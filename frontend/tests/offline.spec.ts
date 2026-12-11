import { describe, expect, it } from 'vitest'
import { useOnlineStatus } from '@/utils/offline'

describe('useOnlineStatus', () => {
  it('初始值与 navigator.onLine 一致', () => {
    const status = useOnlineStatus()
    expect(status.value).toBe(navigator.onLine)
  })

  it('window offline 事件 → false', () => {
    const status = useOnlineStatus()
    window.dispatchEvent(new Event('offline'))
    expect(status.value).toBe(false)
  })

  it('window online 事件 → true', () => {
    const status = useOnlineStatus()
    window.dispatchEvent(new Event('offline'))
    expect(status.value).toBe(false)
    window.dispatchEvent(new Event('online'))
    expect(status.value).toBe(true)
  })

  it('返回的是 ref', () => {
    const status = useOnlineStatus()
    expect(typeof status.value).toBe('boolean')
  })
})
