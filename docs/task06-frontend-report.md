# 任务06 前端审计与测试报告

- 时间：2026-12-11（本日完成，末次实测见 §4 测试矩阵）
- 范围：`frontend/`（src/views 全部页面 + 路由守卫 + 网络层 + 测试）。**未改动** `backend/`、`deploy/`、`.github/`、`backend/data/xingce.db`（只读，未触碰）。
- 结论速览：**无纯静态/假数据页面、无死按钮**；发现 2 个 P1 业务缺陷（均已修复）、3 个 P2 缺陷（2 个已修复、1 个留档）；测试侧 1 个 P1 基建缺陷已修复。typecheck / vitest / build 全绿；Playwright 资产已交付但**本机未执行**（无外网，浏览器下载不可用）。

---

## 1. 页面审计（任务一）

### 1.1 页面是否真实调用后端接口 —— 结论：全部真实调用，无纯静态/假数据页面

逐页核对 `src/views/**` 与 `src/api/*.ts` 的对应关系（证据为各视图的 onMounted/watch 加载函数与所调 API 模块）：

| 页面 | 数据来源（均为 `src/api/` 下真实 axios 实例 `http`，前缀 `/api/v1`） |
|---|---|
| DashboardView | `dashboardApi.getStats`（GET /stats）、`knowledgeApi.listCards`（DashboardView.vue:158） |
| QuestionBankView | `questionsApi.getList`（带 q/module/page 等查询参数，QuestionBankView.vue:221 `fetchList`） |
| QuestionDetailView | `questionsApi.getFromList` + `knowledgeApi.listRelations`（QuestionDetailView.vue:51）+ `dashboardApi.addFavorite` |
| PracticeStartView / PracticeSessionView | `practiceApi.createSession` / `getById` / `saveAnswer` / `finish`（stores/practiceSession.ts:280、388、453） |
| WrongBookView | `wrongApi.list / markReviewed`（WrongBookView.vue:491、626） |
| KnowledgeView / KnowledgeCardView | `knowledgeApi.listPoints / listCards / listRelations`（KnowledgeView.vue:245-247、KnowledgeCardView.vue:158-160） |
| FavoritesView | `dashboardApi.getFavorites` |
| AiAssistantView | `aiApi.ask`（POST /tutor/ask） |
| TrainingView / TrainingGenerateView | training 相关 API 模块 |
| StatisticsView | `dashboardApi.getStats` + 模块统计 |
| ProfileView | `userApi` / dashboardApi |
| Exams 系列 | exams API 模块（列表/详情/报告） |
| Admin 系列（13 页） | admin API 模块（AdminKnowledgeView.vue:205、237，KnowledgeCardsView.vue:119、171 等） |
| NotFoundView | 无数据页（合理，非业务页） |

**纯静态/假数据页面清单：空**。所有业务页面均通过 `src/api/index.ts:91` 的 `request()` 包装器发起真实 HTTP 请求；mock 数据仅存在于测试代码（tests/、e2e/）。

### 1.2 无法点击/无功能按钮 —— 结论：未发现死按钮

- 全库 grep `@click=""`（空实现）、`TODO`、`FIXME`、`console.log` 占位：业务代码 0 命中（`console.log` 仅存在于测试/配置文件）。
- 每个按钮均有真实 handler：例 —— AppHeader.vue:30-32 `logout` → `userStore.logout()`；QuestionBankView.vue:306 `practiceOne(row)` → 创建会话并跳转；PracticeSessionView.vue:285 `retryPending`（离线重试）、341 `goAnalysis`、342 `askTutor`、378 `showConfirm = true`（交卷确认）；ErrorState `@retry` → 重新拉列表。
- **死按钮/无功能交互完整清单：空（0 项）**。

### 1.3 路由守卫与登录状态 —— 发现 1 个 P1（已修复）

- 原缺陷 **P1**：`src/router/index.ts:249-253`（修复前）`try { await store.ensureLoaded() } catch {...}` 永远不触发 catch —— `stores/user.ts:85-90` 的 `ensureLoaded()` 内部已捕获异常并返回 boolean（`/auth/me` 失败返回 false），返回值被忽略。**影响**：token 失效时用户仍被放进受保护页，页面各自再报错，未跳登录。**修复**：改为 `const loaded = await store.ensureLoaded().catch(() => false); if (!loaded) return { name: 'login', query: { redirect: to.fullPath } }`（router/index.ts:249-251）。**修复结果**：router-guard.spec.ts 断言「/auth/me 失败 → 跳 /login 且带 redirect」通过。
- 未登录访问受限页：beforeEach（router/index.ts:236-251）→ 跳 `/login?redirect=<原路径>`，登录成功后回跳（LoginView.vue）。已由单测 router-guard.spec.ts 与 e2e core-flow「未登录访问受限页跳转登录」双重覆盖。

### 1.4 网络异常恢复 —— 发现 2 个 P2

- **P2（已留档，未改动）**：全局拦截器无自动重试。`src/api/index.ts:53-62` 仅处理 401（清 token + 回调），网络错误直接 reject 为 `ApiError('网络连接失败…')`（:64-88）。**影响**：瞬时抖动需用户手动重试；**缓解**：错误文案已统一可读（:70-83），且练习场景已有离线队列（见下），页面级 ErrorState 提供「重试」按钮。**修复方案（留档）**：可在拦截器加指数退避重试（仅幂等 GET），或接入 utils/offline 的在线状态监听自动重放。
- **P2（已修复）**：AppHeader 退出登录原只 `localStorage.removeItem('xingce_token')` + emit，绕过 Pinia store，导致内存中的用户态残留。现改为 `void userStore.logout()` + `emit('logout')`（AppHeader.vue:30-32）。
- 离线队列（正常，无缺陷）：练习答案保存走 `stores/practiceSession.ts` 的待存队列（`pendingCount` :121、`flushPending` :429-444、交卷前 `flush` :453）+ 在线恢复自动 flush（:144）+ 页面手动 `retryPending`（PracticeSessionView.vue:285）。

## 2. 缺陷清单汇总（路径 + 严重度 + 一句话）

| # | 位置 | 严重度 | 描述 | 状态 |
|---|---|---|---|---|
| 1 | frontend/src/router/index.ts:249-251（stores/user.ts:85-90） | **P1** | 守卫忽略 `ensureLoaded()` 返回值，token 失效仍放行受保护页 | ✅ 已修复 |
| 2 | frontend/src/views/ai-assistant/AiAssistantView.vue:101-113 | **P1** | 不读取 `route.query.q / qid`，练习页「问 AI」/知识卡「问 AI」跳转携带的预填参数被丢弃 | ✅ 已修复（新增 `applyEntryQuery()`，onMounted 调用） |
| 3 | frontend/src/api/index.ts:53-62 | P2 | 响应拦截器无自动重试（仅 401 处理），瞬时网络抖动需手动重试 | ⚠️ 留档（有 ErrorState 重试 + 练习离线队列缓解） |
| 4 | frontend/src/components/common/AppHeader.vue:30-32 | P2 | 退出登录绕过 Pinia store，内存用户态残留 | ✅ 已修复 |
| 5 | frontend/vitest.config.ts | P1（测试基建） | 无 vue 插件且覆盖 vite.config，`.vue` SFC 无法解析，组件测试全部无法运行 | ✅ 已修复（plugins:[vue()] + '@' alias + jsdom） |
| 6 | frontend/vite build 首次失败：esbuild 临时目录 `Access is denied` | P2（环境） | 系统 %TEMP% ACL 问题导致 esbuild 清理临时文件失败，非代码缺陷；改用项目内 TEMP 后 `✓ built in 9.41s` | ✅ 复现路径记录，代码无改动 |

无 P0 问题。

## 3. 改动清单（生产代码，全部保留业务功能）

| 文件 | 行号 | 改动 |
|---|---|---|
| src/router/index.ts | 249-251 | 守卫消费 `ensureLoaded()` 返回值，失败跳 login（P1 #1） |
| src/views/ai-assistant/AiAssistantView.vue | 101-113 | 新增 `applyEntryQuery()` 消费 `route.query.q/qid`（P1 #2） |
| src/components/common/AppHeader.vue | 30-32 | 退出登录改走 `userStore.logout()`（P2 #4） |
| vitest.config.ts | 全文件 | vue 插件 + alias + jsdom + 排除 e2e/（P1 #5） |
| package.json | scripts | 新增 `"test:e2e": "playwright test"` |
| playwright.config.ts | 新文件 | chromium-desktop / chromium-mobile(390x844, isMobile) 双项目；webServer = `npm run preview -- --port 4173 --strictPort`；trace retain-on-failure |
| e2e/mock-backend.ts | 新文件 | page.route 全拦截 `/api/v1/**` 的 mock 后端（含请求捕获与动态 override），**e2e 不触碰真实 FastAPI/正式库** |
| e2e/core-flow.spec.ts | 新文件 | 8 条用例：登录、题库筛选、练这题进会话、答题→PUT 保存→交卷确认→判分弹窗、错题本、知识卡、AI 对话、未登录跳转 |
| e2e/mobile-offline.spec.ts | 新文件 | 3 条用例：手机视口(390x844) 冒烟（抽屉菜单导航）、手机练习答题、**离线 abort→错误提示→恢复→重试成功** |
| tests/（新增 8 个 spec） | — | router-config、router-guard、filter-query、components、responsive-layout、wrongbook-view、knowledge-card-view、ai-assistant-view |

## 4. 测试矩阵（含末次实测时间与结果）

| 项目 | 命令 | 末次实测 | 结果 | 证据 |
|---|---|---|---|---|
| typecheck | `npm run typecheck`（vue-tsc --noEmit） | 2026-12-11 16:09:28 | ✅ exit 0，0 错误 | m00474（本会话记录） |
| 单测 | `npm run test`（vitest run） | 2026-12-11 16:09:43 | ✅ **Test Files 13 passed (13)，Tests 96 passed (96)**，9.94s | m00476；与 lead 16:10 独立实测 96/96 一致 |
| build | `npm run build` | 2026-12-11 16:21:27 | ✅ `✓ built in 9.41s`（首次失败为 %TEMP% ACL 环境问题，见 #6） | m00500 |
| Playwright | `npm run test:e2e` | **未执行** | ❌ 本机无外网，`npx playwright install chromium` 下载长时间无进展，lead 指示停止（进程已终止） | 配置 + 11 条用例代码已交付 |

## 5. 未验证项与补救命令

1. **Playwright e2e 未执行**（唯一未完成项）。目标机执行：
   ```
   npm install -D @playwright/test   # 已装，若全新环境需执行
   npx playwright install --with-deps chromium
   npm run build                      # e2e webServer 用 vite preview
   npm run test:e2e
   ```
   预期 11 条用例 × 2 个 project = 22 条（mock 后端拦截 `/api/v1/**`，不依赖真实后端、不写正式库）。
2. e2e 用例基于当前 DOM 文案/结构（placeholder、按钮文本、drawer/textarea 结构）编写；若目标机首跑有选择器漂移，按报错微调即可，断言语义不变。
3. 拦截器自动重试（P2 #3）未实现，属增强项非缺陷回归。

## 6. 风险

- **P2 #3（无自动重试）**：弱网下非练习页的写操作（收藏、错题标记）失败需手动重试。
- e2e 未实跑意味着选择器层风险未被验证（逻辑层已被 96 条 vitest 覆盖，路由/守卫/AI 入参/筛选查询/离线队列均有断言）。
- bundle 有 2 个 >500kB chunk（index、ModuleBarChart），可后续 manualChunks 拆分（性能项，非本次范围）。
