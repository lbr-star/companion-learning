import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '../stores/auth'

const HomeView = () => import('../views/HomeView.vue')
const LoginView = () => import('../views/LoginView.vue')
const DashboardView = () => import('../views/DashboardView.vue')
const PasswordView = () => import('../views/PasswordView.vue')
const TeacherRegisterView = () => import('../views/TeacherRegisterView.vue')
const TeacherApprovalView = () => import('../views/TeacherApprovalView.vue')
const ClassManageView = () => import('../views/ClassManageView.vue')
const StudentManageView = () => import('../views/StudentManageView.vue')
const CourseManageView = () => import('../views/CourseManageView.vue')
const HomeworkView = () => import('../views/HomeworkView.vue')
const PrestudyView = () => import('../views/PrestudyView.vue')
const PracticeView = () => import('../views/PracticeView.vue')
const ChallengeView = () => import('../views/ChallengeView.vue')
const AttendanceView = () => import('../views/AttendanceView.vue')
const EvaluationView = () => import('../views/EvaluationView.vue')
const AIView = () => import('../views/AIView.vue')
const AnalyticsView = () => import('../views/AnalyticsView.vue')
const BehaviorEventsView = () => import('../views/BehaviorEventsView.vue')
const BadgeView = () => import('../views/BadgeView.vue')

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', component: HomeView },
    { path: '/login/', component: LoginView },
    { path: '/register/teacher/', component: TeacherRegisterView },
    { path: '/app/', component: DashboardView, meta: { requiresAuth: true } },
    { path: '/password/', component: PasswordView, meta: { requiresAuth: true } },
    { path: '/manage/classes/', component: ClassManageView, meta: { requiresAuth: true, roles: ['admin', 'teacher'] } },
    { path: '/manage/students/', component: StudentManageView, meta: { requiresAuth: true, roles: ['admin', 'teacher'] } },
    { path: '/manage/courses/', component: CourseManageView, meta: { requiresAuth: true, roles: ['admin', 'teacher'] } },
    { path: '/manage/teachers/', component: TeacherApprovalView, meta: { requiresAuth: true, roles: ['admin'] } },
    { path: '/homework/', component: HomeworkView, meta: { requiresAuth: true } },
    { path: '/prestudy/', component: PrestudyView, meta: { requiresAuth: true } },
    { path: '/practice/', component: PracticeView, meta: { requiresAuth: true } },
    { path: '/challenge/', component: ChallengeView, meta: { requiresAuth: true } },
    { path: '/attendance/', component: AttendanceView, meta: { requiresAuth: true } },
    { path: '/evaluation/', component: EvaluationView, meta: { requiresAuth: true } },
    { path: '/ai/', component: AIView, meta: { requiresAuth: true } },
    { path: '/analytics/', component: AnalyticsView, meta: { requiresAuth: true } },
    { path: '/behavior-events/', component: BehaviorEventsView, meta: { requiresAuth: true, roles: ['admin', 'teacher'] } },
    { path: '/badges/', component: BadgeView, meta: { requiresAuth: true } },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  await auth.restore()
  if (to.meta.requiresAuth && !auth.user) return { path: '/login/', query: { next: to.fullPath } }
  const roles = to.meta.roles as string[] | undefined
  if (roles && auth.user && !roles.includes(auth.user.role)) return '/app/'
  if ((to.path === '/login/' || to.path === '/register/teacher/') && auth.user) return '/app/'
})

export default router
