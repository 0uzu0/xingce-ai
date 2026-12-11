import { expect, test, type Page } from '@playwright/test'
import { installMockBackend, type MockBackend } from './mock-backend'

/**
 * 手机视口（390x844，由 chromium-mobile project 提供）冒烟测试 +
 * 网络离线恢复测试（page.route abort 后恢复）。
 */

async function login(page: Page): Promise<void> {
  await page.goto('/login')
  await page.getByPlaceholder('you@example.com').fill('admin@example.com')
  await page.getByPlaceholder('至少 6 位').fill('secret123')
  await page.getByRole('button', { name: '登录' }).click()
  await expect(page).toHaveURL(/dashboard/)
}

let mock: MockBackend

test.beforeEach(async ({ page }) => {
  mock = await installMockBackend(page)
})

test('手机视口：核心页面可用且提供移动端菜单', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await login(page)

  // 仪表盘在窄屏可渲染
  await expect(page.getByText('登录成功，欢迎回来')).toBeVisible()

  // 移动端抽屉菜单存在（AppHeader 的汉堡按钮，md 以下可见）
  const menuButton = page.getByLabel('打开菜单')
  await expect(menuButton).toBeVisible()
  await menuButton.click()
  await expect(page.locator('.n-drawer')).toBeVisible()

  // 通过抽屉导航到题库
  await page.locator('.n-drawer').getByText('题库', { exact: false }).first().click()
  await expect(page).toHaveURL(/question-bank/)
  await expect(page.getByText('Q2023_001').first()).toBeVisible()
})

test('手机视口：练习页选择答案正常', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await login(page)
  await page.goto('/practice/7')
  await expect(page.getByText('甲题：已知现期量与增长率求基期量')).toBeVisible()
  await page.getByText('选项甲', { exact: false }).first().click()
  await expect
    .poll(() => mock.requests.some((r) => r.path === '/practice/sessions/7/answers'))
    .toBe(true)
})

test('网络中断后恢复：请求失败提示，恢复后可重试成功', async ({ page }) => {
  await login(page)
  await page.goto('/question-bank')
  await expect(page.getByText('Q2023_001').first()).toBeVisible()

  // 断网：之后所有 /api/v1 请求 abort
  let offline = true
  await page.route('**/api/v1/**', (route) => {
    if (offline) {
      void route.abort('internetdisconnected')
    } else {
      void route.continue()
    }
  })

  // 触发一次请求（清筛选会重新拉列表）
  await page.getByRole('button', { name: '清除筛选' }).click()
  // 离线提示出现（拦截器或页面级错误提示）
  await expect(
    page.getByText(/网络|离线|失败|异常|重试/).first(),
  ).toBeVisible({ timeout: 15_000 })

  // 恢复网络
  offline = false
  // 页面提供 ErrorState 的「重试」按钮（ErrorState @retry=fetchList）
  const retry = page.getByRole('button', { name: /重试|重新加载/ }).first()
  await expect(retry).toBeVisible({ timeout: 15_000 })
  await retry.click()
  await expect(page.getByText('Q2023_001').first()).toBeVisible({ timeout: 15_000 })
})
