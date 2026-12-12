<script setup lang="ts">
import { onMounted, ref } from 'vue'
import ManagementShell from '../components/ManagementShell.vue'
import { ApiError } from '../api/client'
import {
  authApi,
  type TeacherApplication,
} from '../api/auth'

const status = ref<TeacherApplication['status']>('pending')
const applications = ref<TeacherApplication[]>([])
const total = ref(0)
const loading = ref(true)
const approvingId = ref<number | null>(null)
const resetTarget = ref<TeacherApplication | null>(null)
const resetPassword = ref('')
const resetPasswordConfirm = ref('')
const resetting = ref(false)
const message = ref('')
const errorMessage = ref('')

function errorText(error: unknown) {
  return error instanceof ApiError ? error.message : '操作失败，请稍后重试'
}

function dateText(value: string | null) {
  if (!value) return '—'
  return new Intl.DateTimeFormat('zh-CN', {
    dateStyle: 'medium', timeStyle: 'short', hour12: false,
  }).format(new Date(value))
}

async function loadApplications() {
  loading.value = true
  errorMessage.value = ''
  try {
    const data = await authApi.teacherApplications(status.value)
    applications.value = data.items
    total.value = data.count
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    loading.value = false
  }
}

async function approve(item: TeacherApplication) {
  if (!window.confirm(`确定审核通过“${item.display_name}（${item.teacher_number}）”的教师账号吗？`)) return
  approvingId.value = item.id
  message.value = ''
  errorMessage.value = ''
  try {
    await authApi.approveTeacher(item.id)
    message.value = `${item.display_name}的教师账号已启用，可以正常登录。`
    await loadApplications()
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    approvingId.value = null
  }
}

async function selectStatus(next: TeacherApplication['status']) {
  status.value = next
  message.value = ''
  await loadApplications()
}

function openPasswordReset(item: TeacherApplication) {
  resetTarget.value = item
  resetPassword.value = ''
  resetPasswordConfirm.value = ''
  errorMessage.value = ''
}

async function submitPasswordReset() {
  if (!resetTarget.value || resetting.value) return
  if (resetPassword.value !== resetPasswordConfirm.value) {
    errorMessage.value = '两次输入的临时密码不一致'
    return
  }
  resetting.value = true
  errorMessage.value = ''
  try {
    await authApi.resetTeacherPassword(resetTarget.value.id, resetPassword.value)
    message.value = `${resetTarget.value.display_name}的临时密码已重置，请通过安全方式告知本人。`
    resetTarget.value = null
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    resetting.value = false
  }
}

onMounted(loadApplications)
</script>

<template>
  <ManagementShell title="教师审核" description="查看公开注册申请，管理员审核通过后教师才能登录。">
    <p v-if="message" class="success" role="status">{{ message }}</p>
    <p v-if="errorMessage" class="notice" role="alert">{{ errorMessage }}</p>

    <section class="summary-grid">
      <button :class="{ active: status === 'pending' }" @click="selectStatus('pending')"><small>等待处理</small><strong>{{ status === 'pending' ? total : '查看' }}</strong><span>待审核申请</span></button>
      <button :class="{ active: status === 'active' }" @click="selectStatus('active')"><small>已完成</small><strong>{{ status === 'active' ? total : '查看' }}</strong><span>已启用教师</span></button>
      <button :class="{ active: status === 'disabled' }" @click="selectStatus('disabled')"><small>不可登录</small><strong>{{ status === 'disabled' ? total : '查看' }}</strong><span>已停用教师</span></button>
    </section>

    <section class="card approval-panel">
      <header><div><p class="eyebrow">ACCOUNT REVIEW</p><h2>{{ status === 'pending' ? '待审核教师申请' : status === 'active' ? '已启用教师' : '已停用教师' }}</h2></div><span>共 {{ total }} 条</span></header>
      <div v-if="loading" class="empty-state">正在读取教师账号…</div>
      <div v-else-if="!applications.length" class="empty-state"><strong>当前没有{{ status === 'pending' ? '待审核申请' : '相关教师账号' }}</strong><span>{{ status === 'pending' ? '新的教师注册后会自动显示在这里。' : '可切换上方状态查看其他账号。' }}</span></div>
      <div v-else class="table-wrap">
        <table class="data-table">
          <thead><tr><th>教师</th><th>工号</th><th>登录用户名</th><th>申请时间</th><th>状态</th><th>审核信息</th><th>操作</th></tr></thead>
          <tbody><tr v-for="item in applications" :key="item.id">
            <td><strong>{{ item.display_name }}</strong></td>
            <td>{{ item.teacher_number }}</td>
            <td><code>{{ item.username }}</code></td>
            <td>{{ dateText(item.created_at) }}</td>
            <td><span class="status" :class="item.status">{{ item.status_label }}</span></td>
            <td><template v-if="item.approved_at">{{ item.approved_by || '管理员' }}<br><small>{{ dateText(item.approved_at) }}</small></template><span v-else>—</span></td>
            <td><div class="row-actions"><button v-if="item.status === 'pending'" class="button primary compact" :disabled="approvingId !== null" @click="approve(item)">{{ approvingId === item.id ? '处理中…' : '审核通过' }}</button><button class="button ghost compact" :disabled="approvingId !== null" @click="openPasswordReset(item)">重置密码</button></div></td>
          </tr></tbody>
        </table>
      </div>
    </section>

    <div v-if="resetTarget" class="dialog-backdrop" @click.self="resetTarget = null">
      <form class="card dialog" @submit.prevent="submitPasswordReset">
        <header><div><p class="eyebrow">SECURE RESET</p><h2>重置教师密码</h2></div><button type="button" aria-label="关闭" @click="resetTarget = null">×</button></header>
        <p>账号：<strong>{{ resetTarget.username }}</strong> · {{ resetTarget.display_name }}</p>
        <label>新密码<input v-model="resetPassword" type="password" autocomplete="new-password" minlength="8" required></label>
        <label>再次输入<input v-model="resetPasswordConfirm" type="password" autocomplete="new-password" minlength="8" required></label>
        <small>重置后原密码立即失效，教师可直接长期使用新密码，也可登录后主动修改。</small>
        <div class="dialog-actions"><button type="button" class="button ghost" @click="resetTarget = null">取消</button><button class="button primary" :disabled="resetting">{{ resetting ? '重置中…' : '确认重置' }}</button></div>
      </form>
    </div>
  </ManagementShell>
</template>

<style scoped>
.summary-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-bottom:18px}.summary-grid button{display:grid;gap:5px;padding:17px 19px;border:1px solid #e3e8f1;border-radius:14px;color:#7d899c;background:#fff;text-align:left;box-shadow:0 5px 18px rgba(30,41,82,.035)}.summary-grid button.active{border-color:#aebdf8;background:#f3f5ff;box-shadow:0 8px 24px rgba(47,84,235,.09)}.summary-grid small{font-size:10px}.summary-grid strong{color:#263650;font-size:22px}.summary-grid span{font-size:11px}.approval-panel{overflow:hidden}.approval-panel>header{display:flex;align-items:center;justify-content:space-between;padding:20px 22px 12px}.approval-panel h2{margin:4px 0 0;font-size:18px}.approval-panel header>span{color:#8e99aa;font-size:11px}.table-wrap{overflow:auto;padding:0 22px 22px}.data-table{width:100%;min-width:900px;border-collapse:collapse}.data-table th,.data-table td{padding:13px 9px;border-top:1px solid #edf0f5;text-align:left;font-size:12px}.data-table th{color:#8995a7;font-size:10px}.data-table code{padding:3px 6px;border-radius:5px;color:#40547e;background:#f1f4f8}.data-table small{color:#929dac}.status{display:inline-block;padding:5px 9px;border-radius:999px;font-size:10px;font-weight:800}.status.pending{color:#8d620e;background:#fff2cf}.status.active{color:#14735e;background:#e4f8f1}.status.disabled{color:#a13e4d;background:#ffe9ed}.row-actions{display:flex;gap:6px;white-space:nowrap}.compact{min-height:34px;padding:7px 11px;font-size:11px}.empty-state{display:grid;place-items:center;gap:7px;min-height:230px;padding:30px;color:#8b96a7}.empty-state strong{color:#445168}.dialog-backdrop{position:fixed;inset:0;z-index:80;display:grid;place-items:center;padding:20px;background:rgba(13,22,43,.48);backdrop-filter:blur(4px)}.dialog{width:min(480px,100%);padding:24px}.dialog header{display:flex;align-items:flex-start;justify-content:space-between}.dialog h2{margin:4px 0 0}.dialog header button{border:0;color:#7c8798;background:transparent;font-size:24px}.dialog>p{color:#69768a}.dialog label{display:grid;gap:7px;margin-top:13px;color:#536176;font-size:12px;font-weight:700}.dialog input{height:42px;padding:0 11px;border:1px solid #d9e0eb;border-radius:9px}.dialog>small{display:block;margin-top:12px;color:#8793a5;line-height:1.6}.dialog-actions{display:flex;justify-content:flex-end;gap:9px;margin-top:20px}@media(max-width:720px){.summary-grid{grid-template-columns:1fr}.approval-panel>header{align-items:flex-start;gap:12px;flex-direction:column}}
</style>
