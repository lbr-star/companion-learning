<script setup lang="ts">
import { reactive, ref } from 'vue'
import { authApi, type RegistrationResult } from '../api/auth'
import { ApiError } from '../api/client'

const form = reactive({
  username: '',
  display_name: '',
  teacher_number: '',
  password: '',
  passwordConfirm: '',
})
const submitting = ref(false)
const errorMessage = ref('')
const successMessage = ref('')
const registration = ref<RegistrationResult | null>(null)

function firstDetail(error: ApiError): string | undefined {
  const value = Object.values(error.details)[0]
  if (Array.isArray(value)) return String(value[0])
  return typeof value === 'string' ? value : undefined
}

async function submit() {
  if (submitting.value) return
  errorMessage.value = ''
  successMessage.value = ''
  if (form.password !== form.passwordConfirm) {
    errorMessage.value = '两次输入的密码不一致'
    return
  }
  submitting.value = true
  try {
    const result = await authApi.registerTeacher({
      username: form.username.trim(),
      display_name: form.display_name.trim(),
      teacher_number: form.teacher_number.trim(),
      password: form.password,
    })
    registration.value = result
    successMessage.value = result.message
  } catch (error) {
    errorMessage.value = error instanceof ApiError
      ? firstDetail(error) ?? error.message
      : '提交失败，请稍后重试'
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="form-page">
    <header class="shell topbar">
      <RouterLink class="brand" to="/"><img class="brand-mark" src="/brand-logo.png" alt="" />伴学小叮当</RouterLink>
      <RouterLink class="link-button" to="/login/">返回登录</RouterLink>
    </header>
    <main class="shell page-grid">
      <div>
        <p class="eyebrow">教师注册</p>
        <h1 class="page-title">创建教师账号</h1>
        <p class="muted intro">填写教师身份信息并提交申请。管理员审核通过后，才能使用用户名和密码登录教师工作台。</p>
      </div>
      <section v-if="successMessage" class="card result" role="status">
        <span class="result-icon">✓</span>
        <h2>申请已提交</h2>
        <p>{{ successMessage }}</p>
        <div class="account-reminder"><small>登录用户名</small><strong>{{ registration?.username }}</strong><span>请妥善保存注册时设置的密码；系统和管理员都无法查看原密码。</span></div>
        <RouterLink class="button primary" to="/login/">返回登录页</RouterLink>
      </section>
      <form v-else class="card form" @submit.prevent="submit">
        <label for="display-name">姓名</label>
        <input id="display-name" v-model="form.display_name" autocomplete="name" maxlength="150" required />
        <label for="teacher-number">教师工号</label>
        <input id="teacher-number" v-model="form.teacher_number" maxlength="32" required />
        <label for="username">用户名</label>
        <input id="username" v-model="form.username" autocomplete="username" maxlength="150" required />
        <label for="password">密码</label>
        <input id="password" v-model="form.password" type="password" autocomplete="new-password" required />
        <small>至少 8 位，避免纯数字或常见密码。</small>
        <label for="password-confirm">确认密码</label>
        <input id="password-confirm" v-model="form.passwordConfirm" type="password" autocomplete="new-password" required />
        <p v-if="errorMessage" class="notice" role="alert">{{ errorMessage }}</p>
        <button class="button primary" type="submit" :disabled="submitting">
          {{ submitting ? '注册中…' : '立即注册' }}
        </button>
      </form>
    </main>
  </div>
</template>

<style scoped>
.form-page { min-height: 100vh; background: radial-gradient(circle at 10% 20%, #e1f4f0, transparent 35%), #f4f8fb; }
.page-grid { display: grid; grid-template-columns: .9fr 1.1fr; gap: 7%; align-items: start; padding: 60px 0 80px; }
.intro { line-height: 1.8; max-width: 440px; }
.form { padding: 30px 34px; display: flex; flex-direction: column; }
label { font-weight: 700; margin: 10px 0 7px; }
input { height: 44px; border: 1px solid #bfd0db; border-radius: 9px; padding: 0 12px; background: #fff; }
small { color: #718697; margin-top: 6px; }
.form .button { margin-top: 24px; }
.result { padding: 45px; text-align: center; }
.account-reminder{display:grid;gap:5px;margin:20px auto 0;padding:15px;border-radius:11px;background:#f1f4fc}.account-reminder small,.account-reminder span{color:#718096}.account-reminder strong{font-size:19px}.account-reminder span{font-size:11px;line-height:1.6}
.result-icon { display: grid; place-items: center; width: 58px; height: 58px; border-radius: 50%; color: #fff; background: #178466; font-size: 30px; margin: auto; }
.result .button { display: inline-block; margin-top: 18px; text-decoration: none; }
@media (max-width: 760px) { .page-grid { grid-template-columns: 1fr; padding-top: 35px; gap: 28px; } .form { padding: 24px; } }
</style>
