# 前端开发契约（views 层唯一权威说明）

> 所有视图开发子代理必须先读本文件。**只写自己范围内的文件**，不要改 `src/api`、`src/stores`、`src/router`、`src/types`、`src/components`、`src/layouts`、`src/composables`、`package.json`。

## 技术栈与约定

- Vue 3 `<script setup lang="ts">`，TypeScript strict，**禁止 `any`**（用具体类型或 `unknown` 收窄）。
- Naive UI（`import { NButton, NInput, NSelect, NSpin, NTag, NModal, NForm, NFormItem, NInputNumber, NSwitch, NEmpty, NResult, NDescriptions, NDescriptionsItem, NTimeline, NTimelineItem, NAlert, NProgress, NTabs, NTabPane, NDrawer, NDrawerContent, NRadioGroup, NRadioButton, NCheckbox, NDatePicker, NBadge, NAvatar, NPopconfirm, NCode } from 'naive-ui'`），Tailwind 工具类做布局。
- 消息反馈用 `useMessage()` / `useDialog()`（App.vue 已装 Provider），不要 `alert()`。
- 所有列表页必须有 **loading / empty / error / data** 四态；所有操作必须有成功/失败反馈。
- 禁止随机数、假数据、`Math.random()` 冒充业务数据。演示数据只能出现在 `import.meta.env.DEV && import.meta.env.VITE_USE_MOCK === 'true'` 分支里，且要显式标注「演示数据」。
- 每个页面统一结构：`PageHeader` + 内容区；用 `PageContainer` 由布局提供，页面内不要再套。
- 中文文案；金额/时间用 `@/utils/format`。

## 可用的 API 模块（`@/api/*`，全部返回 Promise，失败抛 `ApiError`）

```ts
import * as authApi from '@/api/auth'        // login({email,password}) register({email,password,full_name?,role?}) me() logout()
import * as dashboardApi from '@/api/dashboard' // stats(days?) wrongQuestions(includeResolved?) reviewQueue(limit?) markReviewed(id) favorites() addFavorite(qid) removeFavorite(id) health()
import * as questionsApi from '@/api/questions' // list({q,module,second_level,qid,limit,offset}) search(q,limit) getFromList(qid)
import * as practiceApi from '@/api/practice'   // start(payload) get(sessionId) autosave(sessionId,questionId,answer,seconds?) finish(sessionId)
import * as examsApi from '@/api/exams'         // generate(payload) get(sessionId) finish(sessionId) report(sessionId)
import * as knowledgeApi from '@/api/knowledge' // listPoints() listCards(pointId?) listRelations(questionId?) createPoint/createCard/createRelation
import * as aiApi from '@/api/ai'               // ask({message?,question?,question_id?,qid?,user_answer?,history?})
import * as adminApi from '@/api/admin'         // adminStats() repos() registerRepo() syncRepo(id,dryRun) syncHistory() distillTasks(status?) distillEnqueue() distillProcess() rebuildSearch() + createPoint/createCard/createRelation
```

## 类型（`@/types/api`）

`User, Question, QuestionListResult, SearchHit, SearchResult, SessionQuestion, PracticeSession, AnswerResult, PracticeStartRequest, ExamGenerateRequest, ExamReport, ExamReportItem, WrongQuestion, Favorite, UserStats, KnowledgePoint, KnowledgeCard, KnowledgeRelation, TutorMessage, TutorReply, RepoInfo, SyncHistory, SyncReport, DistillTask, AdminStats, HealthInfo, Paginated<T>`。
需要新类型时在**自己的视图文件内**定义并导出，不要改 `types/api.ts`。

## 可复用组件（`@/components/...`，签名已固定）

- `common/PageHeader.vue` props `{ title: string; subtitle?: string }` + slot `extra`
- `common/StatCard.vue` props `{ label: string; value: string|number; hint?: string; tone?: 'primary'|'success'|'warning'|'error' }`
- `common/DataCard.vue` slot 容器（白卡）
- `common/FilterPanel.vue` slots `filters` / `actions`
- `common/SearchBar.vue` `v-model` + `@search`（内部 300ms 防抖）+ `placeholder` + `loading`
- `common/DataTable.vue` props `{ columns: {key,title,width?}[], rows: Record<string,unknown>[], loading?, rowKey? }`，`@row-click`，内置空态
- `common/EmptyState.vue` / `LoadingState.vue` / `ErrorState.vue` props `{ message?: string }`，ErrorState `@retry`
- `common/ConfirmDialog.vue` props `{ show, title, content, loading? }`，`@confirm @cancel`
- `common/Pagination.vue` props `{ page, pageSize, total }`，`@update:page @update:page-size`
- `common/ProgressIndicator.vue` props `{ current, total, label? }`
- `common/AppSidebar.vue` / `AppHeader.vue` 由布局使用，视图里不要用
- `question/QuestionCard.vue` props `{ question: Question; index?: number; showAnswer?: boolean; selected?: string }`，`@select(key: string)`
- `question/AnswerOption.vue` props `{ optionKey, content, state?: 'normal'|'selected'|'correct'|'wrong', disabled? }`，`@click`
- `knowledge/KnowledgeCardView.vue` props `{ card: KnowledgeCard }`
- `charts/TrendLineChart.vue` data `{date,answered,correct}[]`；`ModuleBarChart.vue` data `{module,accuracy,answered}[]`；`AbilityRadarChart.vue` data `{module,accuracy}[]`；`TimeSpentChart.vue` data `{date,minutes}[]`；`WeakPointChart.vue` data `{name,accuracy,count}[]`；均 props `{ data, loading? }`
- `exam/CountdownTimer.vue` props `{ remainingSeconds, warning? }`；`exam/AnswerSheet.vue` props `{ total, answered: number[], marked: number[], current: number }`，`@jump(index)`

## Store

- `useUserStore`（`@/stores/user`）：`user, token, isAdmin, isAuthenticated, displayName, login(email,pwd), register(payload), fetchMe(), logout(), ensureLoaded()`
- `usePracticeSessionStore`（`@/stores/practiceSession`）：答题会话状态机，**练习页与考试页都必须用它**
  - state：`sessionId, mode, status('idle'|'loading'|'active'|'finished'|'error'), error, questions: SessionQuestion[], currentIndex, answers: Record<number, LocalAnswer>, marked: number[], remainingSeconds, submitting, online, syncError, syncedCount`
  - getters：`currentQuestion, total, answeredIds, answeredCount, isFinished, hasPending, pendingCount`
  - actions：`bindNetwork()→()=>void`、`load(sessionId, mode)`、`goTo(i)`、`next()`、`prev()`、`toggleMark(id?)`、`isMarked(id)`、`selectAnswer(qid, answer, seconds?)`、`selectAnswerDebounced(qid, answer, seconds?)`（**UI 走这个**：本地立即生效、网络按题 2s 防抖上报）、`scheduleSync(qid, seconds?)`、`flushScheduled()`、`flushScheduledFor(qid)`、`cancelScheduled()`、`syncAnswer(qid, seconds?)`、`flushPending()`、`finish()`、`tick(sec)`、`setRemaining(sec|null)`、`reset()`
  - 常量：`AUTOSAVE_DEBOUNCE_MS = 2000`（设计规范 §6「2 秒防抖自动保存」）
  - `goTo()` 切题前会 `flushScheduledFor(当前题)`，确保切题不丢答案；`flushPending()` 开头 `cancelScheduled()`，避免同答案重复提交

## 路由名（跳转用 `router.push({ name })`）

学习端：`dashboard, question-bank, question-detail(/question-bank/:qid), practice, practice-session(/practice/:sessionId), practice-analysis(/practice/:sessionId/analysis/:recordId), exam-config, exam-session(/exams/:id), exam-report(/exams/:id/report), knowledge, knowledge-detail(/knowledge/:id), wrong-book, favorites, ai-assistant, statistics, profile, login`
管理端：`admin-dashboard, admin-repositories, admin-questions, admin-sync, admin-history, admin-distillation, admin-knowledge, admin-cards, admin-models, admin-prompts, admin-logs, admin-settings`

## 后端能力边界（重要，别调不存在的接口）

- 题目**没有**单题详情端点：用 `questionsApi.getFromList(qid)`（内部 `list({qid})`）。
- 练习/考试会话共用 `PracticeSession` 结构，`questions[i].question` 已内嵌题目内容（stem/options/answer/explanation），`answered_at` 可用于冲突判断。
- 收藏删除按**题目 id**：`DELETE /favorites/{question_id}`（后端 `review_service.remove_favorite(user_id, question_id)` 按 question_id 匹配，不是收藏记录 id）。传 `favorite.question_id`；接口返回 `{"message": "not found"}` 表示记录已不存在，前端应从列表移除并提示。
- `Question` payload 含 `material`（材料文本）与 `images`（图片路径数组），题目详情页可直接渲染。
- 知识库读接口对登录用户开放；写接口需要 admin。
- 模型/Prompt/日志/设置**已有**后端端点（`/admin/models`、`/admin/prompts`、`/admin/logs`、`/admin/settings`），封装在 `frontend/src/api/adminConfig.ts`：模型密钥只存环境变量名（`api_key_env`），响应只回显掩码，前端**绝不展示明文密钥**。
- 管理端「题库管理」用 `questionsApi.list` + 管理操作提示；「更新历史」用 `adminApi.syncHistory`。

## 键盘快捷键（设计规范 §6）

`@/composables/useAnswerKeyboard` 提供统一绑定，答题页与考试页共用：

```ts
useAnswerKeyboard({ onChoose, onPrev, onNext, onToggleMark })
```

- `A`–`D` 选择选项，`←`/`→` 上一题/下一题，`M` 标记，`Enter` 下一题
- 焦点位于 input / textarea / contentEditable 时**不劫持**按键
- 组件卸载时自动解绑

## 交付要求

每个视图文件 100–300 行为宜，逻辑完整：请求 → 四态 → 交互 → 反馈。完成后运行 `frontend\node_modules\.bin\vue-tsc.CMD --noEmit`，确保**你负责的文件**零错误（其他文件若有既有错误请报告而不是改它）。
