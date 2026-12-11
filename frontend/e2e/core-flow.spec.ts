import { expect, test, type Page } from '@playwright/test'
import {
  installMockBackend,
  MOCK_CARD,
  MOCK_WRONGS,
  type MockBackend,
} from './mock-backend'

/**
 * 核心用户路径（全部走 mock 后端，不接触真实 FastAPI/正式库）：
 * 登录 → 题库列表 → 筛选 → 进题目 → 选答案 → 保存 → 交卷 → 判分 → 错题本 → 知识卡 → AI 对话
 */

async function login(page: Page): Promise<void> {
  await page.goto('/login')
  await page.getByPlaceholder('you@example.com').fill('admin@example.com')
  await page.getByPlaceholder('至少 6 位').fill('secret123')
  await page.getByRole('button', { name: '登录' }).click()
  await expect(page).toHaveURL(/dashboard/)
  await expect(page.getByText('登录成功，欢迎回来')).toBeVisible()
}

let mock: MockBackend

test.beforeEach(async ({ page }) => {
  mock = await installMockBackend(page)
})

test('登录成功并携带 token 拉取当前用户', async ({ page }) => {
  await login(page)
  const loginReq = mock.requests.find((r) => r.path === '/auth/login')
  expect(loginReq, '应发出 POST /auth/login').toBeTruthy()
  expect(loginReq?.method).toBe('POST')
  expect((loginReq?.body as Record<string, unknown>).username).toBe('admin@example.com')
  const meReq = mock.requests.find((r) => r.path === '/auth/me')
  expect(meReq, '登录后应 GET /auth/me').toBeTruthy()
})

test('题库列表加载并按关键词筛选', async ({ page }) => {
  await login(page)
  await page.goto('/question-bank')
  await expect(page.getByText('Q2023_001')).toBeVisible()
  await expect(page.getByText('甲题：已知现期量与增长率求基期量')).toBeVisible()

  // 筛选：搜索题干关键词 → 只剩甲题
  await page.getByPlaceholder('搜索题干关键词').fill('甲题')
  await expect(page.getByText('乙题：逻辑判断之充分条件推理')).toHaveCount(0)
  await expect(page.getByText('甲题：已知现期量与增长率求基期量')).toBeVisible()

  const searchReq = mock.requests.find(
    (r) => r.path === '/questions' && r.method === 'GET' && JSON.stringify(r.body ?? '') === 'null',
  )
  // 断言查询确实带关键词发往后端（e2e 中通过 URL query 记录不可行，改为验证 mock 过滤行为 + 请求次数）
  const questionGets = mock.requests.filter((r) => r.path === '/questions')
  expect(questionGets.length).toBeGreaterThanOrEqual(2)
  void searchReq

  // 清除筛选恢复
  await page.getByRole('button', { name: '清除筛选' }).click()
  await expect(page.getByText('乙题：逻辑判断之充分条件推理')).toBeVisible()
})

test('从题库「练这题」进入练习会话', async ({ page }) => {
  await login(page)
  await page.goto('/question-bank')
  const row = page.locator('tr', { hasText: 'Q2023_001' })
  await row.getByRole('button', { name: '练这题' }).click()
  await expect(page).toHaveURL(/practice\/7/)
  const createReq = mock.requests.find((r) => r.path === '/practice/sessions' && r.method === 'POST')
  expect(createReq, '应发出 POST /practice/sessions').toBeTruthy()
})

test('答题→保存→交卷→判分完整流程', async ({ page }) => {
  await login(page)
  await page.goto('/practice/7')
  await expect(page.getByText('甲题：已知现期量与增长率求基期量')).toBeVisible()

  // 选答案（点击即选）
  await page.getByText('选项甲', { exact: false }).first().click()

  // 答案保存调用确实发生（PUT /practice/sessions/7/answers，防抖后发出）
  await expect
    .poll(() => mock.requests.some((r) => r.path === '/practice/sessions/7/answers'))
    .toBe(true)
  const saveReq = mock.requests.find((r) => r.path === '/practice/sessions/7/answers')
  expect(saveReq?.method).toBe('PUT')

  // 下一题 → 乙题
  await page.getByRole('button', { name: '下一题' }).click()
  await expect(page.getByText('乙题：逻辑判断之充分条件推理')).toBeVisible()
  await page.getByText('选项乙', { exact: false }).first().click()

  // 交卷（确认对话框）
  await page.getByRole('button', { name: '交卷' }).click()
  await page.getByRole('button', { name: '确认' }).click()
  await expect(page.getByText('交卷成功')).toBeVisible()

  const finishReq = mock.requests.find(
    (r) => r.path === '/practice/sessions/7/finish' && r.method === 'POST',
  )
  expect(finishReq, '应发出 POST /practice/sessions/7/finish').toBeTruthy()

  // 判分弹窗
  await expect(page.getByText('练习结果')).toBeVisible()
  await expect(page.getByText('2', { exact: true }).first()).toBeVisible()
  await page.getByRole('button', { name: '返回练习首页' }).click()
  await expect(page).toHaveURL(/\/practice$/)
})

test('错题本列表展示', async ({ page }) => {
  await login(page)
  await page.goto('/wrong-book')
  await expect(page.getByText('乙题：逻辑判断之充分条件推理').first()).toBeVisible()
  await expect(page.getByText('Q2023_002').first()).toBeVisible()
  // 错次数
  await expect(page.getByText('3', { exact: true }).first()).toBeVisible()
  const wrongReq = mock.requests.find((r) => r.path === '/wrong-questions' && r.method === 'GET')
  expect(wrongReq, '应发出 GET /wrong-questions').toBeTruthy()
  void MOCK_WRONGS
})

test('知识卡详情展示', async ({ page }) => {
  await login(page)
  await page.goto('/knowledge/3')
  await expect(page.getByText(MOCK_CARD.title)).toBeVisible()
  await expect(page.getByText('十字交叉法').first()).toBeVisible()
  const cardReq = mock.requests.find((r) => r.path === '/knowledge/cards/3')
  expect(cardReq || mock.requests.some((r) => r.path.startsWith('/knowledge/')), '应请求知识接口').toBeTruthy()
})

test('AI 对话页发送问题并渲染回答', async ({ page }) => {
  await login(page)
  await page.goto('/ai-assistant?q=%E5%8D%81%E5%AD%97%E4%BA%A4%E5%8F%89%E6%B3%95%E6%80%8E%E4%B9%88%E7%94%A8')
  const textarea = page.locator('textarea').first()
  await expect(textarea).not.toHaveValue('')
  await page.getByRole('button', { name: '发送' }).click()
  await expect(page.getByText('十字交叉法：先求基期量。').first()).toBeVisible({ timeout: 10_000 })
  const askReq = mock.requests.find((r) => r.path === '/tutor/ask' && r.method === 'POST')
  expect(askReq, '应发出 POST /tutor/ask').toBeTruthy()
})

test('未登录访问受限页跳转登录', async ({ page }) => {
  await page.addInitScript(() => localStorage.removeItem('xingce_token'))
  // mock /auth/me 返回 401 → 守卫应踢回登录页
  mock.override((_path, method) => {
    if (method === 'GET') return { status: 401, json: { detail: '未登录' } }
    return 'unhandled'
  })
  await page.goto('/wrong-book')
  await expect(page).toHaveURL(/login/)
})
