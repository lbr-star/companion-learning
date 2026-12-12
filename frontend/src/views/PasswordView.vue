<script setup lang="ts">
import { ref } from 'vue'
import AppShell from '../components/AppShell.vue'
import { ApiError } from '../api/client'
import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()
const currentPassword = ref('')
const newPassword = ref('')
const passwordConfirm = ref('')
const submitting = ref(false)
const errorMessage = ref('')
const successMessage = ref('')

function firstDetail(error: ApiError): string | undefined {
  const value = Object.values(error.details)[0]
  if (Array.isArray(value)) return String(value[0])
  return typeof value === 'string' ? value : undefined
}

async function submit() {
  errorMessage.value = ''
  successMessage.value = ''
  if (newPassword.value !== passwordConfirm.value) {
    errorMessage.value = '两次输入的新密码不一致'
    return
  }
  submitting.value = true
  try {
    await auth.changePassword(currentPassword.value, newPassword.value)
    currentPassword.value = ''
    newPassword.value = ''
    passwordConfirm.value = ''
    successMessage.value = '密码已修改，当前登录状态继续有效。'
  } catch (error) {
    errorMessage.value = error instanceof ApiError
      ? firstDetail(error) ?? error.message
      : '密码修改失败，请稍后重试'
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <AppShell title="账号安全" subtitle="更新登录密码并保护账号数据">
    <div class="password-main">
      <form class="card form" @submit.prevent="submit">
        <p class="eyebrow">账号安全</p>
        <h1 class="page-title">修改密码</h1>
        <label for="current-password">当前密码</label>
        <input id="current-password" v-model="currentPassword" type="password" autocomplete="current-password" required />
        <label for="new-password">新密码</label>
        <input id="new-password" v-model="newPassword" type="password" autocomplete="new-password" required />
        <small v-if="auth.user?.role === 'student'">学生密码不限制长度或复杂度，但不能为空。</small>
        <small v-else>至少 8 位，避免纯数字、常见密码或与账号信息相似。</small>
        <label for="confirm-password">确认新密码</label>
        <input id="confirm-password" v-model="passwordConfirm" type="password" autocomplete="new-password" required />
        <p v-if="errorMessage" class="notice" role="alert">{{ errorMessage }}</p>
        <p v-if="successMessage" class="success" role="status">{{ successMessage }}</p>
        <button class="button primary" type="submit" :disabled="submitting">
          {{ submitting ? '保存中…' : '保存新密码' }}
        </button>
      </form>
    </div>
  </AppShell>
</template>

<style scoped>
.password-main { display: grid; place-items: center; padding: 65px 0 90px; }
.form { width: min(100%, 520px); padding: 35px; display: flex; flex-direction: column; }
label { font-weight: 700; margin: 13px 0 8px; }
input { height: 46px; border: 1px solid #bfd0db; border-radius: 9px; padding: 0 12px; }
small { color: #718697; margin-top: 7px; line-height: 1.5; }
.form .button { margin-top: 24px; }
.success { padding: 12px 14px; border-radius: 10px; background: #e8f7ee; color: #176b42; }
</style>
