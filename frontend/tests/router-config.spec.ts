import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import router from '@/router'

/** 路由配置表测试：校验路由表结构、命名唯一性、守卫元信息。 */
describe('router 配置表', () => {
  it('核心业务路由全部存在且已命名', () => {
    const names = new Set(router.getRoutes().map((item) => String(item.name)))
    const required = [
      'dashboard',
      'question-bank',
      'question-detail',
      'practice',
      'practice-session',
      'practice-analysis',
      'wrong-book',
      'knowledge',
      'ai-assistant',
      'profile',
      'login',
      'not-found',
    ]
    for (const name of required) {
      expect(names.has(name), `缺少路由 name=${name}`).toBe(true)
    }
  })

  it('路由 name 全局唯一（未命名路由除外）', () => {
    const named = router
      .getRoutes()
      .filter((item) => item.name !== undefined)
      .map((item) => String(item.name))
    expect(named.length).toBeGreaterThan(20)
    expect(new Set(named).size).toBe(named.length)
  })

  it('每条路由都有组件或重定向', () => {
    for (const record of router.getRoutes()) {
      const hasComponent =
        Boolean(record.components?.default) || Boolean(record.redirect) || record.children.length > 0
      expect(hasComponent, `路由 ${String(record.name)} (${record.path}) 缺少组件`).toBe(true)
    }
  })

  it('登录页标记为 public，无需登录可访问', () => {
    const login = router.resolve('/login')
    expect(login.meta.public).toBe(true)
  })

  it('管理端路由均带 meta.admin，且被 /admin 前缀分组', () => {
    const adminRoutes = router.getRoutes().filter((item) => item.meta.admin === true)
    expect(adminRoutes.length).toBeGreaterThan(0)
    for (const record of adminRoutes) {
      expect(record.path.startsWith('/admin')).toBe(true)
    }
  })

  it('业务路由视图按需懒加载（动态 import）', () => {
    // vue-router 内部会包装懒加载组件（对象或函数均可能），
    // 这里直接校验路由表源码确实使用 () => import() 动态导入。
    const source = readFileSync(process.cwd() + '/src/router/index.ts', 'utf-8')
    const dynamicImports = source.match(/\(\) => import\(/g) ?? []
    expect(dynamicImports.length).toBeGreaterThan(20)
    // 且路由注册的不是静态导入的 UserLayout/AdminLayout 之外的业务视图
    const staticViewImports = source.match(/import \w+View from/g) ?? []
    expect(staticViewImports.length).toBe(0)
  })

  it('核心路径可被 resolve 解析', () => {
    expect(router.resolve('/dashboard').matched.length).toBeGreaterThan(0)
    expect(router.resolve('/question-bank').matched.length).toBeGreaterThan(0)
    expect(router.resolve('/practice/1').matched.length).toBeGreaterThan(0)
    expect(router.resolve('/wrong-book').matched.length).toBeGreaterThan(0)
    expect(router.resolve('/knowledge').matched.length).toBeGreaterThan(0)
    expect(router.resolve('/ai-assistant').matched.length).toBeGreaterThan(0)
    expect(router.resolve('/profile').matched.length).toBeGreaterThan(0)
  })

  it('带参数路由解析参数', () => {
    const session = router.resolve({ name: 'practice-session', params: { sessionId: '9' } })
    expect(session.params.sessionId).toBe('9')
    const detail = router.resolve({ name: 'question-detail', params: { qid: 'Q2023_001' } })
    expect(detail.params.qid).toBe('Q2023_001')
  })
})
