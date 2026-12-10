import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'
import LearningLayout from '@/layouts/LearningLayout.vue'
import AdminLayout from '@/layouts/AdminLayout.vue'

const routes: RouteRecordRaw[] = [
  {
    path: '/',
    component: LearningLayout,
    children: [
      { path: '', name: 'dashboard', component: () => import('@/views/dashboard/Dashboard.vue'), meta: { title: '学习概览' } },
      { path: 'questions', name: 'questions', component: () => import('@/views/questions/QuestionBank.vue'), meta: { title: '题库' } },
      { path: 'questions/:qid', name: 'question-detail', component: () => import('@/views/questions/QuestionDetail.vue'), meta: { title: '题目详情' } },
      { path: 'practice', name: 'practice', component: () => import('@/views/practice/Practice.vue'), meta: { title: '专项练习' } },
      { path: 'exams', name: 'exams', component: () => import('@/views/exams/ExamCenter.vue'), meta: { title: '模考中心' } },
      { path: 'wrong', name: 'wrong', component: () => import('@/views/wrong/WrongBook.vue'), meta: { title: '错题本' } },
      { path: 'knowledge', name: 'knowledge', component: () => import('@/views/knowledge/KnowledgeCenter.vue'), meta: { title: '知识中心' } },
      { path: 'ai', name: 'ai', component: () => import('@/views/ai/AITutor.vue'), meta: { title: 'AI 辅导' } },
      { path: 'statistics', name: 'statistics', component: () => import('@/views/statistics/Statistics.vue'), meta: { title: '学习统计' } },
      { path: 'profile', name: 'profile', component: () => import('@/views/profile/Profile.vue'), meta: { title: '个人中心' } },
    ],
  },
  {
    path: '/admin',
    component: AdminLayout,
    children: [
      { path: '', name: 'admin-dashboard', component: () => import('@/views/admin/AdminDashboard.vue'), meta: { title: '管理后台' } },
    ],
  },
  { path: '/:pathMatch(.*)*', redirect: '/' },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
  scrollBehavior: () => ({ top: 0 }),
})

router.afterEach((to) => {
  const title = (to.meta.title as string | undefined) || '行测智学'
  document.title = `${title} · 行测智学`
})

export default router
