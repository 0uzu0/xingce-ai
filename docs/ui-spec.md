# UI 组件规范

本规范对应 `frontend/` 中已实现的设计系统。所有页面必须复用这里的 token 与组件，不得各自定义颜色、圆角或阴影。

## 1. 设计 Token

| Token | 值 | 用途 |
| --- | --- | --- |
| `brand` | `#2563EB` | 主色：主按钮、选中态、链接、图表主序列 |
| `brand-light` | `#EFF6FF` | 主色浅底：图标底座、选中标签 |
| `brand-dark` | `#1D4ED8` | 主色 hover / active |
| `success` | `#10B981` | 正确、同步成功、正向指标 |
| `ink` | `#1E293B` | 主文字 |
| `muted` | `#64748B` | 次级文字、说明 |
| `canvas` | `#F5F7FB` | 页面背景 |
| `shadow-card` | `0 1px 3px rgba(0,0,0,.08), 0 1px 2px rgba(0,0,0,.04)` | 卡片阴影 |

定义位置：`frontend/tailwind.config.js`（Tailwind 扩展）与 `frontend/src/style.css`（`:root` 变量）。Naive UI 主题覆盖在 `frontend/src/App.vue`。

### 圆角

- 页面级卡片：`12px`（`rounded-xl`）
- 内容卡片 / 面板：`10px`（`rounded-lg`）
- 输入框、按钮：`8px`（`rounded-lg`，Naive UI 默认已对齐）

### 间距与布局

- 左侧导航：`230px`（`AppSidebar.vue`），折叠后由 Naive UI 抽屉承载。
- 顶部栏：`64px`（`AppHeader.vue`）。
- 内容区：`p-4 sm:p-6`，卡片间距 `gap-4`。
- 断点：`sm` 640、`md` 768、`lg` 1024、`xl` 1280。
- 禁止横向溢出：所有网格容器加 `min-w-0`，长文本 `break-words` / `truncate`，图表容器 `overflow-hidden`。

## 2. 组件清单

| 组件 | 文件 | Props | 说明 |
| --- | --- | --- | --- |
| `AppHeader` | `src/components/common/AppHeader.vue` | — | 顶部栏：面包屑、全局搜索、同步状态灯、用户菜单 |
| `AppSidebar` | `src/components/common/AppSidebar.vue` | `groups` | 左侧导航，学习端与管理端按分组切换 |
| `PageHeader` | `src/components/common/PageHeader.vue` | `title`, `subtitle?` | 页面标题区，支持 `#extra` 插槽 |
| `PageContainer` | `src/components/common/PageContainer.vue` | — | 内容区容器，统一内边距 |
| `StatCard` | `src/components/common/StatCard.vue` | `label`, `value?`, `hint?`, `tone?` | 指标卡；`value` 未提供时显示 `—` |
| `DataCard` | `src/components/common/DataCard.vue` | — | 内容卡片容器 |
| `DataTable` | `src/components/common/DataTable.vue` | `columns`, `data` | 通用表格 |
| `FilterPanel` | `src/components/common/FilterPanel.vue` | — | 筛选条容器 |
| `SearchBar` | `src/components/common/SearchBar.vue` | `placeholder?` | 搜索输入条 |
| `EmptyState` | `src/components/common/EmptyState.vue` | `message`, `description?` | 空态 |
| `LoadingState` | `src/components/common/LoadingState.vue` | `message?` | 加载态 |
| `ErrorState` | `src/components/common/ErrorState.vue` | `message`, `description?` | 错误态 + 重试 |
| `ConfirmDialog` | `src/components/common/ConfirmDialog.vue` | `show`, `title`, `content`, `loading?` | 危险操作二次确认 |
| `Pagination` | `src/components/common/Pagination.vue` | `page`, `pageSize`, `total` | 分页器 |
| `ProgressIndicator` | `src/components/common/ProgressIndicator.vue` | `current`, `total`, `label?` | 进度条 |
| `QuestionCard` | `src/components/question/QuestionCard.vue` | `question`, `state?` | 题目卡片 |
| `AnswerOption` | `src/components/question/AnswerOption.vue` | `optionKey`, `content`, `state`, `disabled?` | 选项，normal/selected/correct/wrong 四态 |
| `AnswerSheet` | `src/components/exam/AnswerSheet.vue` | `total`, `answered`, `marked`, `current` | 答题卡 |
| `CountdownTimer` | `src/components/exam/CountdownTimer.vue` | `remainingSeconds` | 考试倒计时 |
| `KnowledgeCardView` | `src/components/knowledge/KnowledgeCardView.vue` | `card` | 知识卡 |
| `useChart` | `src/composables/useChart.ts` | — | ECharts 实例挂载、resize、销毁 |

### 使用约定

- 任何异步区块必须具备 loading / error / empty / 数据四态（用 `LoadingState`、`ErrorState`、`EmptyState` 承载），禁止用假数据占位。
- 指标卡固定四列：`grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4`。
- 图表必须自适应容器宽度；容器需有确定高度（建议 `260px`），并在 `onUnmounted` 销毁实例。

## 3. 页面结构

学习端（`UserLayout.vue`，路由 `/`）：

| 路由 | 视图 | 关键内容 |
| --- | --- | --- |
| `/` | `views/dashboard/DashboardView.vue` | 欢迎区、四张统计卡、答题趋势、模块正确率、最近练习/错题 |
| `/questions` | `views/question-bank/QuestionBankView.vue` | 关键词/年份/地区/模块筛选、分页列表 |
| `/questions/:id` | `views/question-bank/QuestionDetailView.vue` | 题干、选项、官方答案与解析、知识点、收藏/标记 |
| `/practice` | `views/practice/PracticeStartView.vue` | 会话创建（范围/模块/数量） |
| `/practice/:sessionId` | `views/practice/PracticeSessionView.vue` | 三栏逐题作答、防抖自动保存、交卷 |
| `/practice/:sessionId/analysis/:recordId` | `views/analysis/AnalysisView.vue` | 官方解析 / AI 讲解 / 最快解法 / 考点知识卡 / 易错点 / 同类真题 |
| `/exams` | `views/exam/ExamConfigView.vue` | 试卷选择与考试配置 |
| `/exams/:id` | `views/exam/ExamSessionView.vue` | 限时答题、倒计时、自动交卷 |
| `/exams/:id/report` | `views/exam/ExamReportView.vue` | 正确率、模块/考点分布、逐题明细 |
| `/wrong` | `views/wrong-book/WrongBookView.vue` | 错题列表、按模块/考点筛选、重做 |
| `/favorites` | `views/wrong-book/FavoritesView.vue` | 收藏题目列表 |
| `/knowledge` | `views/knowledge/KnowledgeView.vue` | 考点树、知识卡、关联考点 |
| `/knowledge/:pointId` | `views/knowledge/KnowledgeCardView.vue` | 知识卡详情与关联题目 |
| `/ai` | `views/ai-assistant/AiAssistantView.vue` | 提问、来源引用、免责声明 |
| `/statistics` | `views/statistics/StatisticsView.vue` | 趋势、模块分布、正确率对比 |
| `/profile` | `views/profile/ProfileView.vue` | 学习计划、历史记录、账号 |

后台（`AdminLayout.vue`，路由 `/admin`）12 页：`views/admin/` 下的 `AdminDashboardView.vue`（系统概览）、`RepositoriesView.vue`（GitHub 仓库管理）、`AdminQuestionsView.vue`（题库管理）、`SyncView.vue`（题库同步）、`SyncHistoryView.vue`（更新历史）、`DistillationView.vue`（蒸馏队列/处理/审核）、`AdminKnowledgeView.vue`（考点管理）、`KnowledgeCardsView.vue`（知识卡审核）、`ModelsView.vue`（模型管理）、`PromptsView.vue`（Prompt 管理）、`LogsView.vue`（日志管理）、`SettingsView.vue`（系统设置）。

## 4. 交互规范

- 主操作按钮使用 `type="primary"`，每屏最多一个主按钮。
- 危险操作（删除、覆盖、重建索引）必须二次确认，并说明影响范围。
- 所有请求错误统一经 `src/api/index.ts` 的 `ApiError` 转换后展示中文文案。
- 登录态失效（401）跳转登录并清除本地 token；token 存于 `localStorage` 的 `xingce_token`。
- 禁止 `innerHTML` / `v-html` / `eval`，远程文本一律 `{{ }}` 插值渲染。

## 5. 无障碍与响应式

- 正文最小字号 `12px`（仅用于标签），主要阅读文本 `14px` 起。
- 可点击元素最小点击区域 `32×32`。
- 表格在窄屏改为卡片列表，不横向滚动整页。
- 颜色对比：`ink`/`canvas` 与 `muted`/`canvas` 均满足 WCAG AA 正文对比要求。
