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

- 左侧导航：`230px`（`SideNav.vue`），折叠后由 Naive UI 抽屉承载。
- 顶部栏：`64px`（`AppHeader.vue`）。
- 内容区：`p-4 sm:p-6`，卡片间距 `gap-4`。
- 断点：`sm` 640、`md` 768、`lg` 1024、`xl` 1280。
- 禁止横向溢出：所有网格容器加 `min-w-0`，长文本 `break-words` / `truncate`，图表容器 `overflow-hidden`。

## 2. 组件清单

| 组件 | 文件 | Props | 说明 |
| --- | --- | --- | --- |
| `AppHeader` | `src/components/AppHeader.vue` | `title?` | 顶部栏：用户、日期、退出 |
| `SideNav` | `src/components/SideNav.vue` | `items` | 左侧导航，学习端与后台共用 |
| `PageHeader` | `src/components/PageHeader.vue` | `label: string`, `description?: string`, `count?: number \| string` | 页面标题区，带图标与计数徽标 |
| `StatCard` | `src/components/StatCard.vue` | `label: string`, `value?: string \| number`, `suffix?: string`, `tone?: 'blue' \| 'green' \| 'slate' \| 'amber'` | 指标卡；`value` 未提供时显示 `—` |
| `StatePanel` | `src/components/StatePanel.vue` | `loading?`, `error?`, `empty?`, `emptyDescription?`, `minHeight?` | 统一加载 / 错误 / 空态容器，默认 `minHeight=180` |
| `useChart` | `src/composables/useChart.ts` | — | ECharts 实例挂载、resize、销毁 |

### 使用约定

- 任何异步区块必须包在 `StatePanel` 内，按 `loading → error → empty → 内容` 的顺序渲染，禁止用假数据占位。
- 指标卡固定四列：`grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4`。
- 图表必须自适应容器宽度；容器需有确定高度（建议 `260px`），并在 `onUnmounted` 销毁实例。

## 3. 页面结构

学习端（`LearningLayout.vue`，路由 `/`）：

| 路由 | 视图 | 关键内容 |
| --- | --- | --- |
| `/` | `views/dashboard/Dashboard.vue` | 欢迎区、四张统计卡、答题趋势、模块正确率、最近练习/错题 |
| `/questions` | `views/questions/QuestionBank.vue` | 关键词/年份/地区/模块筛选、分页列表 |
| `/questions/:qid` | `views/questions/QuestionDetail.vue` | 题干、选项、官方答案与解析、知识点、收藏/标记 |
| `/practice` | `views/practice/Practice.vue` | 会话创建、逐题作答、自动保存、交卷 |
| `/exams` | `views/exams/ExamCenter.vue` | 试卷选择、计时、答题卡、交卷报告 |
| `/wrong` | `views/wrong/WrongBook.vue` | 错题列表、按模块/考点筛选、重做 |
| `/knowledge` | `views/knowledge/KnowledgeCenter.vue` | 考点树、知识卡、关联考点 |
| `/ai` | `views/ai/AITutor.vue` | 提问、来源引用、免责声明 |
| `/statistics` | `views/statistics/Statistics.vue` | 趋势、模块分布、正确率对比 |
| `/profile` | `views/profile/Profile.vue` | 学习计划、历史记录、账号 |

后台（`AdminLayout.vue`，路由 `/admin`）：`views/admin/AdminDashboard.vue`，含系统概览、同步状态、蒸馏队列、模型与 Prompt 配置入口。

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
