<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import { installStudentTranslation, useStudentLocale } from '../i18n/studentLocale'
import AppIcon from './AppIcon.vue'

defineProps<{ title: string; subtitle?: string }>()
const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const mobileOpen = ref(false)
const loggingOut = ref(false)
const layout = ref<HTMLElement | null>(null)

const isManager = computed(() => auth.user?.role === 'admin' || auth.user?.role === 'teacher')
const isStudent = computed(() => auth.user?.role === 'student')
const { locale, toggleLocale } = useStudentLocale()
const translation = installStudentTranslation(layout, isStudent)
const roleLabel = computed(() => ({ admin: '管理员', teacher: '教师端', student: '学生端' }[auth.user?.role ?? 'student']))
const navGroups = computed(() => isManager.value ? [
  { title: '总览', items: [{ to: '/app/', label: '工作台', icon: 'home' }] },
  { title: '基础管理', items: [
    ...(auth.user?.role === 'admin' ? [{ to: '/manage/teachers/', label: '教师审核', icon: 'users' }] : []),
    { to: '/manage/classes/', label: '班级管理', icon: 'class' },
    { to: '/manage/students/', label: '学生账号', icon: 'users' },
    { to: '/manage/courses/', label: '课程内容', icon: 'course' },
  ] },
  { title: '教学任务', items: [
    { to: '/analytics/', label: '学情分析', icon: 'analytics' },
    { to: '/behavior-events/', label: '行为关联', icon: 'timeline' },
    { to: '/badges/', label: '班级奖章', icon: 'evaluation' },
    { to: '/attendance/', label: '课堂考勤', icon: 'attendance' },
    { to: '/prestudy/', label: '预习数据', icon: 'prestudy' },
    { to: '/homework/', label: '作业与批改', icon: 'homework' },
    { to: '/practice/', label: '练习管理', icon: 'practice' },
    { to: '/challenge/', label: '闯关游戏', icon: 'practice' },
    { to: '/evaluation/', label: '学生评价', icon: 'evaluation' },
    { to: '/ai/', label: 'AI 教学助手', icon: 'ai' },
  ] },
] : [
  { title: '学习空间', items: [
    { to: '/app/', label: '学习首页', icon: 'home' },
    { to: '/analytics/', label: '我的学情', icon: 'analytics' },
    { to: '/badges/', label: '我的奖章', icon: 'evaluation' },
    { to: '/prestudy/', label: '我的预习', icon: 'prestudy' },
    { to: '/homework/', label: '我的作业', icon: 'homework' },
    { to: '/practice/', label: '我的练习', icon: 'practice' },
    { to: '/challenge/', label: '闯关游戏', icon: 'practice' },
    { to: '/attendance/', label: '我的考勤', icon: 'attendance' },
    { to: '/evaluation/', label: '我的评价', icon: 'evaluation' },
    { to: '/ai/', label: 'AI 学习助手', icon: 'ai' },
  ] },
])

watch(() => route.fullPath, () => { mobileOpen.value = false })
onMounted(translation.start)
onUnmounted(translation.stop)

async function logout() {
  loggingOut.value = true
  try { await auth.logout(); await router.replace('/login/') }
  finally { loggingOut.value = false }
}
</script>

<template>
  <div ref="layout" class="app-layout" :class="`role-${auth.user?.role ?? 'student'}`">
    <button v-if="mobileOpen" class="sidebar-backdrop" aria-label="关闭导航" @click="mobileOpen = false" />
    <aside class="app-sidebar" :class="{ open: mobileOpen }">
      <RouterLink class="sidebar-brand" to="/app/">
        <img class="brand-symbol" src="/brand-logo.png" alt="" />
        <span><strong>伴学小叮当</strong><small>AI 课堂助手 · {{ roleLabel }}</small></span>
      </RouterLink>
      <div class="sidebar-context"><span class="context-dot" /><div><small>当前空间</small><strong>{{ isManager ? '教学管理中心' : '在线学习中心' }}</strong></div></div>
      <nav class="sidebar-nav" aria-label="应用导航">
        <section v-for="group in navGroups" :key="group.title">
          <p>{{ group.title }}</p>
          <RouterLink v-for="item in group.items" :key="item.to" :to="item.to"><AppIcon :name="item.icon" /> <span>{{ item.label }}</span></RouterLink>
        </section>
      </nav>
      <div class="sidebar-account">
        <div class="avatar">{{ auth.user?.display_name?.slice(0, 1) ?? '叮' }}</div>
        <div class="account-copy"><strong>{{ auth.user?.display_name }}</strong><small>{{ auth.user?.username }} · {{ roleLabel }}</small></div>
        <button v-if="isStudent" class="language-toggle" type="button" :title="locale === 'zh-CN' ? '切换为英文' : 'Switch to Chinese'" :aria-label="locale === 'zh-CN' ? '切换为英文' : 'Switch to Chinese'" @click="toggleLocale"><AppIcon name="language" :size="16" /><b>{{ locale === 'zh-CN' ? 'EN' : 'ZH' }}</b></button>
        <button :disabled="loggingOut" title="退出登录" aria-label="退出登录" @click="logout"><AppIcon name="logout" :size="17" /></button>
      </div>
    </aside>
    <div class="app-column">
      <header class="app-header">
        <div class="header-title"><button class="mobile-menu" aria-label="打开导航" @click="mobileOpen = true"><AppIcon name="menu" /></button><div><h1>{{ title }}</h1><p v-if="subtitle">{{ subtitle }}</p></div></div>
        <div class="header-actions"><span class="live-chip"><i />实时数据</span><RouterLink class="header-user" to="/password/"><span>{{ auth.user?.display_name }}</span><AppIcon name="key" :size="16" /></RouterLink></div>
      </header>
      <main class="app-content"><slot /></main>
    </div>
  </div>
</template>

<style scoped>
.app-layout{min-height:100vh;display:grid;grid-template-columns:232px minmax(0,1fr);background:#f5f7fb}.app-sidebar{position:sticky;top:0;height:100vh;z-index:30;display:flex;flex-direction:column;padding:0 12px 14px;color:#d8e2f6;background:linear-gradient(180deg,#0f1b3d 0%,#14244e 58%,#172554 100%);box-shadow:8px 0 30px rgba(15,27,61,.08)}.sidebar-brand{height:74px;display:flex;align-items:center;gap:11px;padding:0 8px;color:#fff;text-decoration:none;border-bottom:1px solid rgba(255,255,255,.08)}.brand-symbol{display:block;width:40px;height:40px;object-fit:contain;filter:drop-shadow(0 8px 14px rgba(82,104,255,.32))}.sidebar-brand>span:last-child{display:grid;gap:2px}.sidebar-brand strong{font-size:15px}.sidebar-brand small{font-size:10px;color:rgba(255,255,255,.48)}.sidebar-context{display:flex;gap:10px;align-items:center;margin:14px 4px 10px;padding:11px 12px;border:1px solid rgba(255,255,255,.08);border-radius:11px;background:rgba(255,255,255,.045)}.context-dot{width:8px;height:8px;border-radius:50%;background:#55d6be;box-shadow:0 0 0 4px rgba(85,214,190,.12)}.sidebar-context div{display:grid;gap:2px}.sidebar-context small{font-size:10px;color:rgba(255,255,255,.42)}.sidebar-context strong{font-size:12px;color:#fff}.sidebar-nav{flex:1;overflow:auto;padding:2px 0}.sidebar-nav section{margin:14px 0}.sidebar-nav p{margin:0 11px 6px;font-size:10px;letter-spacing:.1em;color:rgba(255,255,255,.36)}.sidebar-nav a{display:flex;align-items:center;gap:11px;min-height:42px;margin:3px 0;padding:0 12px;border-radius:9px;color:rgba(236,242,255,.68);font-size:13px;font-weight:600;text-decoration:none;transition:background .18s,color .18s,transform .18s}.sidebar-nav a:hover{color:#fff;background:rgba(255,255,255,.06);transform:translateX(2px)}.sidebar-nav a.router-link-active{color:#fff;background:rgba(143,165,255,.16);box-shadow:inset 3px 0 #8fa5ff}.role-student .sidebar-nav a.router-link-active{background:rgba(85,214,190,.14);box-shadow:inset 3px 0 #55d6be}.sidebar-account{display:flex;align-items:center;gap:7px;padding:12px 7px 2px;border-top:1px solid rgba(255,255,255,.08)}.avatar{display:grid;place-items:center;width:34px;height:34px;border-radius:10px;color:#fff;background:rgba(255,255,255,.14);font-weight:800}.account-copy{min-width:0;flex:1;display:grid;gap:2px}.account-copy strong,.account-copy small{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.account-copy strong{font-size:12px;color:#fff}.account-copy small{font-size:10px;color:rgba(255,255,255,.42)}.sidebar-account button{display:grid;place-items:center;width:32px;height:32px;border:0;border-radius:8px;color:rgba(255,255,255,.5);background:transparent}.sidebar-account button:hover{color:#fff;background:rgba(255,255,255,.08)}.sidebar-account .language-toggle{display:flex;width:auto;min-width:43px;gap:3px;padding:0 6px;border:1px solid rgba(255,255,255,.1);font-size:9px}.language-toggle b{font-size:9px}.app-column{min-width:0}.app-header{position:sticky;top:0;z-index:20;height:72px;display:flex;align-items:center;justify-content:space-between;gap:20px;padding:0 30px;border-bottom:1px solid #e7ebf3;background:rgba(255,255,255,.88);backdrop-filter:blur(16px)}.header-title{display:flex;align-items:center;gap:12px}.header-title h1{margin:0;font-size:17px;color:#17213a}.header-title p{margin:3px 0 0;font-size:11px;color:#8a96aa}.header-actions{display:flex;align-items:center;gap:12px}.live-chip{display:flex;align-items:center;gap:7px;padding:7px 10px;border:1px solid #e6eaf2;border-radius:999px;color:#69778d;background:#fff;font-size:11px}.live-chip i{width:7px;height:7px;border-radius:50%;background:#30c99e;box-shadow:0 0 0 4px rgba(48,201,158,.12)}.header-user{display:flex;align-items:center;gap:8px;padding:8px 11px;border-radius:10px;color:#354258;background:#f4f6fa;text-decoration:none;font-size:12px;font-weight:700}.app-content{width:min(1360px,100%);margin:0 auto;padding:28px 30px 70px}.mobile-menu{display:none;border:0;background:transparent}.sidebar-backdrop{display:none}.role-student .live-chip i{background:#55d6be}@media(max-width:820px){.app-layout{grid-template-columns:1fr}.app-sidebar{position:fixed;left:0;transform:translateX(-105%);width:232px;transition:transform .22s ease}.app-sidebar.open{transform:none}.sidebar-backdrop{display:block;position:fixed;inset:0;z-index:25;border:0;background:rgba(10,18,38,.48);backdrop-filter:blur(3px)}.mobile-menu{display:grid;place-items:center;width:38px;height:38px;border-radius:9px;color:#263650;background:#eef1f7}.app-header{height:66px;padding:0 16px}.header-title p,.live-chip,.header-user span{display:none}.app-content{padding:20px 14px 55px}}@media(prefers-reduced-motion:reduce){*{scroll-behavior:auto!important;transition:none!important}}
</style>
