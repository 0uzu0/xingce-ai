import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'
import UserLayout from '@/layouts/UserLayout.vue'
import AdminLayout from '@/layouts/AdminLayout.vue'
import { getToken } from '@/api'
import { useUserStore } from '@/stores/user'

const routes: RouteRecordRaw[] = [
  {
    path: '/login',
    name: 'login',
    component: () => import('@/views/auth/LoginView.vue'),
    meta: { title: '登录', public: true },
  },
  {
    path: '/',
    component: UserLayout,
    children: [
      { path: '', redirect: { name: 'dashboard' } },
      {
        path: 'dashboard',
        name: 'dashboard',
        component: () => import('@/views/dashboard/DashboardView.vue'),
        meta: { title: '学习首页' },
      },
      {
        path: 'question-bank',
        name: 'question-bank',
        component: () => import('@/views/question-bank/QuestionBankView.vue'),
        meta: { title: '题库中心' },
      },
      {
        path: 'question-bank/:qid',
        name: 'question-detail',
        component: () => import('@/views/question-bank/QuestionDetailView.vue'),
        meta: { title: '题目详情' },
      },
      {
        path: 'practice',
        name: 'practice',
        component: () => import('@/views/practice/PracticeStartView.vue'),
        meta: { title: '专项练习' },
      },
      {
        path: 'practice/:sessionId',
        name: 'practice-session',
        component: () => import('@/views/practice/PracticeSessionView.vue'),
        meta: { title: '答题' },
      },
      {
        path: 'practice/:sessionId/analysis/:recordId',
        name: 'practice-analysis',
        component: () => import('@/views/analysis/AnalysisView.vue'),
        meta: { title: '答题解析' },
      },
      {
        path: 'exams',
        name: 'exam-config',
        component: () => import('@/views/exam/ExamConfigView.vue'),
        meta: { title: '模拟考试' },
      },
      {
        path: 'exams/:id',
        name: 'exam-session',
        component: () => import('@/views/exam/ExamSessionView.vue'),
        meta: { title: '考试进行中' },
      },
      {
        path: 'exams/:id/report',
        name: 'exam-report',
        component: () => import('@/views/exam/ExamReportView.vue'),
        meta: { title: '成绩报告' },
      },
      {
        path: 'knowledge',
        name: 'knowledge',
        component: () => import('@/views/knowledge/KnowledgeView.vue'),
        meta: { title: '知识库' },
      },
      {
        path: 'knowledge/:id',
        name: 'knowledge-detail',
        component: () => import('@/views/knowledge/KnowledgeCardView.vue'),
        meta: { title: '知识卡' },
      },
      {
        path: 'wrong-book',
        name: 'wrong-book',
        component: () => import('@/views/wrong-book/WrongBookView.vue'),
        meta: { title: '错题本' },
      },
      {
        path: 'favorites',
        name: 'favorites',
        component: () => import('@/views/wrong-book/FavoritesView.vue'),
        meta: { title: '收藏夹' },
      },
      {
        path: 'ai-assistant',
        name: 'ai-assistant',
        component: () => import('@/views/ai-assistant/AiAssistantView.vue'),
        meta: { title: 'AI 助手' },
      },
      {
        path: 'training',
        name: 'training-plan',
        component: () => import('@/views/training/TrainingPlanView.vue'),
        meta: { title: '训练计划' },
      },
      {
        path: 'training/generate',
        name: 'training-generate',
        component: () => import('@/views/training/TrainingGenerateView.vue'),
        meta: { title: 'AI 生成题' },
      },
      {
        path: 'statistics',
        name: 'statistics',
        component: () => import('@/views/statistics/StatisticsView.vue'),
        meta: { title: '学习统计' },
      },
      {
        path: 'profile',
        name: 'profile',
        component: () => import('@/views/profile/ProfileView.vue'),
        meta: { title: '个人中心' },
      },
    ],
  },
  {
    path: '/admin',
    component: AdminLayout,
    meta: { admin: true },
    children: [
      { path: '', redirect: { name: 'admin-dashboard' } },
      {
        path: 'dashboard',
        name: 'admin-dashboard',
        component: () => import('@/views/admin/AdminDashboardView.vue'),
        meta: { title: '系统仪表盘', admin: true },
      },
      {
        path: 'repositories',
        name: 'admin-repositories',
        component: () => import('@/views/admin/RepositoriesView.vue'),
        meta: { title: '仓库管理', admin: true },
      },
      {
        path: 'questions',
        name: 'admin-questions',
        component: () => import('@/views/admin/AdminQuestionsView.vue'),
        meta: { title: '题库管理', admin: true },
      },
      {
        path: 'sync',
        name: 'admin-sync',
        component: () => import('@/views/admin/SyncView.vue'),
        meta: { title: '题库同步', admin: true },
      },
      {
        path: 'history',
        name: 'admin-history',
        component: () => import('@/views/admin/SyncHistoryView.vue'),
        meta: { title: '更新历史', admin: true },
      },
      {
        path: 'distillation',
        name: 'admin-distillation',
        component: () => import('@/views/admin/DistillationView.vue'),
        meta: { title: '蒸馏任务', admin: true },
      },
      {
        path: 'knowledge',
        name: 'admin-knowledge',
        component: () => import('@/views/admin/AdminKnowledgeView.vue'),
        meta: { title: '考点管理', admin: true },
      },
      {
        path: 'cards',
        name: 'admin-cards',
        component: () => import('@/views/admin/KnowledgeCardsView.vue'),
        meta: { title: '知识卡审核', admin: true },
      },
      {
        path: 'models',
        name: 'admin-models',
        component: () => import('@/views/admin/ModelsView.vue'),
        meta: { title: '模型管理', admin: true },
      },
      {
        path: 'prompts',
        name: 'admin-prompts',
        component: () => import('@/views/admin/PromptsView.vue'),
        meta: { title: 'Prompt 管理', admin: true },
      },
      {
        path: 'logs',
        name: 'admin-logs',
        component: () => import('@/views/admin/LogsView.vue'),
        meta: { title: '日志管理', admin: true },
      },
      {
        path: 'settings',
        name: 'admin-settings',
        component: () => import('@/views/admin/SettingsView.vue'),
        meta: { title: '系统设置', admin: true },
      },
      {
        path: 'knowledge-review',
        name: 'admin-knowledge-review',
        component: () => import('@/views/admin/KnowledgeReviewView.vue'),
        meta: { title: '知识审核', admin: true },
      },
      {
        path: 'publish',
        name: 'admin-publish',
        component: () => import('@/views/admin/PublishView.vue'),
        meta: { title: '发布管理', admin: true },
      },
      {
        path: 'update-reports',
        name: 'admin-update-reports',
        component: () => import('@/views/admin/UpdateReportsView.vue'),
        meta: { title: '更新报告', admin: true },
      },
    ],
  },
  { path: '/:pathMatch(.*)*', name: 'not-found', component: () => import('@/views/NotFoundView.vue') },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
  scrollBehavior: () => ({ top: 0 }),
})

router.beforeEach(async (to) => {
  const isPublic = Boolean(to.meta.public)
  const token = getToken()

  if (!isPublic && !token) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }
  if (isPublic && token && to.name === 'login') {
    return { name: 'dashboard' }
  }
  if (!token) return true

  const store = useUserStore()
  const loaded = await store.ensureLoaded().catch(() => false)
  if (!loaded) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }
  const needsAdmin = to.matched.some((record) => record.meta.admin)
  if (needsAdmin && !store.isAdmin) {
    return { name: 'dashboard' }
  }
  return true
})

router.afterEach((to) => {
  const title = (to.meta.title as string | undefined) || '行测智学'
  document.title = `${title} · 行测智学`
})

export default router
