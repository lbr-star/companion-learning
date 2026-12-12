<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ApiError } from '../api/client'
import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const username = ref('')
const password = ref('')
const submitting = ref(false)
const errorMessage = ref('')

async function submit() {
  if (submitting.value) return
  submitting.value = true
  errorMessage.value = ''
  try {
    await auth.login(username.value.trim(), password.value)
    const next = typeof route.query.next === 'string' && route.query.next.startsWith('/')
      && !route.query.next.startsWith('//') ? route.query.next : '/app/'
    await router.replace(next)
  } catch (error) {
    errorMessage.value = error instanceof ApiError ? error.message : '登录失败，请稍后重试'
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="login-page">
    <header class="shell topbar">
      <RouterLink class="brand" to="/"><img class="brand-mark" src="/brand-logo.png" alt="" />伴学小叮当</RouterLink>
    </header>
    <main class="login-main shell">
      <div class="welcome">
        <span class="welcome-kicker">AI 课堂助手</span>
        <h1>让教学过程清晰可见</h1>
        <p>连接班级、课程、作业与练习，让每一次教学和学习都有真实数据支撑。</p>
        <div class="feature-list"><span><b>01</b>角色化教学工作台</span><span><b>02</b>动态任务与结果反馈</span><span><b>03</b>全过程权限与数据隔离</span></div>
      </div>
      <form class="card form" @submit.prevent="submit">
        <h2>账号登录</h2>
        <p class="muted">请输入用户名和密码</p>
        <label for="username">用户名</label>
        <input id="username" v-model="username" autocomplete="username" required />
        <label for="password">密码</label>
        <input id="password" v-model="password" type="password" autocomplete="current-password" required />
        <p v-if="errorMessage" class="notice" role="alert">{{ errorMessage }}</p>
        <button class="button primary" type="submit" :disabled="submitting">
          {{ submitting ? '登录中…' : '登录' }}
        </button>
        <div class="form-links">
          <RouterLink to="/register/teacher/">教师注册</RouterLink>
          <a href="/admin/">管理员后台</a>
        </div>
      </form>
    </main>
  </div>
</template>

<style scoped>
.login-page { min-height: 100vh; background: #f5f7fb; }
.login-main { display: grid; grid-template-columns: 1.08fr minmax(330px, 430px); gap: 42px; align-items: stretch; padding-top: min(9vh, 78px); padding-bottom: 70px; }
.welcome { position: relative; overflow: hidden; min-height: 510px; padding: 58px; border-radius: 24px; color: #fff; background: linear-gradient(145deg,#0f1b3d,#172554 64%,#283c7b); box-shadow: 0 24px 60px rgba(15,27,61,.2); }
.welcome::after { content: ''; position: absolute; width: 280px; height: 280px; right: -90px; bottom: -95px; border: 1px solid rgba(255,255,255,.12); border-radius: 50%; box-shadow: 0 0 0 45px rgba(255,255,255,.025),0 0 0 90px rgba(255,255,255,.018); }
.welcome-kicker { display: inline-flex; padding: 6px 11px; border: 1px solid rgba(255,255,255,.16); border-radius: 999px; background: rgba(255,255,255,.06); font-size: 11px; letter-spacing: .08em; }
.welcome h1 { max-width: 470px; margin: 28px 0 17px; font-size: clamp(34px,4vw,54px); line-height: 1.12; letter-spacing: -.05em; }
.welcome>p { max-width: 500px; color: rgba(236,243,255,.68); line-height: 1.9; }
.feature-list { position: relative; z-index: 1; display: grid; gap: 12px; margin-top: 52px; }
.feature-list span { display: flex; align-items: center; gap: 12px; color: rgba(255,255,255,.78); font-size: 13px; }
.feature-list b { display: grid; place-items: center; width: 31px; height: 31px; border-radius: 9px; color: #aebcff; background: rgba(143,165,255,.12); font-size: 10px; }
.form { align-self: center; padding: 38px; display: flex; flex-direction: column; }
.form h2 { margin: 0 0 5px; font-size: 27px; }
.form > .muted { margin: 0 0 23px; }
label { font-weight: 700; margin: 12px 0 8px; }
input { width: 100%; height: 46px; border: 1px solid #d9e0eb; border-radius: 10px; padding: 0 12px; background: #fff; }
input:focus { border-color: #5269db; box-shadow: 0 0 0 3px rgba(82,105,219,.1); outline: 0; }
.form .button { margin-top: 24px; }
.form-links { margin-top: 22px; display: flex; justify-content: center; gap: 24px; }
.form-links a { color: #5269db; font-size: 13px; text-decoration: none; }
@media (max-width: 820px) { .login-main { grid-template-columns: 1fr; padding-top: 28px; padding-bottom: 50px; gap: 24px; } .welcome { min-height: 320px; padding: 34px; } .feature-list { margin-top: 28px; } .form { width: 100%; padding: 27px; } }
</style>
