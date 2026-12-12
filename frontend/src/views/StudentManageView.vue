<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import ManagementShell from '../components/ManagementShell.vue'
import { ApiError } from '../api/client'
import { learningApi, type ImportPreview, type LearningClass, type Student } from '../api/learning'
import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()
const classes = ref<LearningClass[]>([])
const students = ref<Student[]>([])
const selectedClassId = ref(0)
const search = ref('')
const loading = ref(true)
const saving = ref(false)
const showCreate = ref(false)
const showImport = ref(false)
const message = ref('')
const errorMessage = ref('')
const importFile = ref<File | null>(null)
const preview = ref<ImportPreview | null>(null)
const resetTarget = ref<Student | null>(null)
const resetPassword = ref('')
const form = reactive({ username: '', display_name: '', student_number: '', password: '', learning_class_id: 0 })

function errorText(error: unknown) {
  if (!(error instanceof ApiError)) return '操作失败，请稍后重试'
  const detail = Object.values(error.details)[0]
  return Array.isArray(detail) ? String(detail[0]) : error.message
}

async function loadStudents() {
  loading.value = true
  errorMessage.value = ''
  try {
    students.value = (await learningApi.students(selectedClassId.value || undefined, search.value.trim())).items
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    loading.value = false
  }
}

async function initialize() {
  try {
    classes.value = (await learningApi.classes()).items
    selectedClassId.value = classes.value[0]?.id ?? 0
    form.learning_class_id = selectedClassId.value
    await loadStudents()
  } catch (error) {
    errorMessage.value = errorText(error)
    loading.value = false
  }
}

function openCreate() {
  Object.assign(form, { username: '', display_name: '', student_number: '', password: '', learning_class_id: selectedClassId.value || classes.value[0]?.id || 0 })
  showCreate.value = true
  showImport.value = false
  message.value = ''
}

async function createStudent() {
  saving.value = true
  errorMessage.value = ''
  try {
    await learningApi.createStudent({ ...form })
    message.value = '学生账号已创建，可直接使用初始密码登录。'
    showCreate.value = false
    await loadStudents()
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

async function toggleStatus(student: Student) {
  try {
    const status = student.status === 'active' ? 'disabled' : 'active'
    await learningApi.updateStudent(student.id, { status })
    message.value = status === 'active' ? '学生账号已启用' : '学生账号已停用'
    await loadStudents()
  } catch (error) {
    errorMessage.value = errorText(error)
  }
}

function openReset(student: Student) {
  resetTarget.value = student
  resetPassword.value = ''
  errorMessage.value = ''
}

async function submitReset() {
  if (!resetTarget.value) return
  saving.value = true
  try {
    await learningApi.resetStudentPassword(resetTarget.value.id, resetPassword.value)
    message.value = `已重置 ${resetTarget.value.display_name} 的密码`
    resetTarget.value = null
    await loadStudents()
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

async function removeStudent(student: Student) {
  if (!window.confirm(`确定永久删除学生“${student.display_name}”吗？\n\n该学生的签到、预习、练习、作业、闯关、评价和 AI 辅导记录也会一并删除，此操作不可恢复。`)) return
  saving.value = true
  errorMessage.value = ''
  try {
    await learningApi.deleteStudent(student.id)
    message.value = '学生账号已删除'
    await loadStudents()
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

async function unbindWechat(student: Student) {
  if (!window.confirm(`确定解除“${student.display_name}”的微信绑定吗？该学生的小程序登录会立即失效。`)) return
  saving.value = true
  errorMessage.value = ''
  try {
    await learningApi.unbindStudentWechat(student.id)
    message.value = `已解除 ${student.display_name} 的微信绑定`
    await loadStudents()
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

function chooseFile(event: Event) {
  importFile.value = (event.target as HTMLInputElement).files?.[0] ?? null
  preview.value = null
}

async function previewImport() {
  if (!selectedClassId.value || !importFile.value) {
    errorMessage.value = '请先选择班级和导入文件'
    return
  }
  saving.value = true
  errorMessage.value = ''
  try {
    preview.value = await learningApi.previewStudentImport(selectedClassId.value, importFile.value)
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

async function confirmImport() {
  if (!preview.value?.can_confirm) return
  saving.value = true
  try {
    const result = await learningApi.confirmStudentImport(selectedClassId.value, preview.value.rows)
    message.value = `导入完成：新建 ${result.created} 人，加入班级 ${result.enrolled_existing} 人。`
    preview.value = null
    showImport.value = false
    await loadStudents()
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

onMounted(initialize)
</script>

<template>
  <ManagementShell title="学生管理" description="创建、导入、停用学生账号，并管理登录密码。">
    <template #actions><div class="actions"><button class="button ghost" @click="showImport = !showImport; showCreate = false">批量导入</button><button class="button primary" @click="openCreate">新建学生</button></div></template>
    <p v-if="message" class="success" role="status">{{ message }}</p>
    <p v-if="errorMessage" class="notice" role="alert">{{ errorMessage }}</p>

    <form v-if="showCreate" class="card panel form-grid" @submit.prevent="createStudent">
      <div class="form-field"><label>姓名</label><input v-model="form.display_name" required /></div>
      <div class="form-field"><label>学号</label><input v-model="form.student_number" required /></div>
      <div class="form-field"><label>用户名</label><input v-model="form.username" autocomplete="off" required /></div>
      <div class="form-field"><label>所属班级</label><select v-model.number="form.learning_class_id" required><option :value="0" disabled>请选择</option><option v-for="item in classes" :key="item.id" :value="item.id">{{ item.name }}</option></select></div>
      <div class="form-field"><label>初始密码</label><input v-model="form.password" type="password" autocomplete="new-password" required /></div>
      <div class="actions form-field full"><button class="button primary" :disabled="saving">{{ saving ? '保存中…' : '创建账号' }}</button><button class="button ghost" type="button" @click="showCreate = false">取消</button></div>
    </form>

    <section v-if="showImport" class="card panel import-panel">
      <h2>批量导入学生</h2>
      <p class="muted">支持 UTF-8 CSV 或 XLSX，列名为：用户名、姓名、学号、初始密码。单次最多 500 人。</p>
      <div class="form-grid"><div class="form-field"><label>目标班级</label><select v-model.number="selectedClassId"><option v-for="item in classes" :key="item.id" :value="item.id">{{ item.name }}</option></select></div><div class="form-field"><label>名单文件</label><input type="file" accept=".csv,.xlsx" @change="chooseFile" /></div></div>
      <div class="actions"><button class="button primary" :disabled="saving" @click="previewImport">解析并预览</button><button class="button ghost" @click="showImport = false">取消</button></div>
      <div v-if="preview" class="preview">
        <p :class="preview.can_confirm ? 'success' : 'notice'">有效 {{ preview.rows.length }} 行，错误 {{ preview.errors.length }} 行。</p>
        <ul v-if="preview.errors.length" class="error-list"><li v-for="item in preview.errors" :key="item.row_number">第 {{ item.row_number }} 行：{{ item.messages.join('；') }}</li></ul>
        <div v-if="preview.rows.length" class="table-wrap"><table class="data-table"><thead><tr><th>行</th><th>姓名</th><th>学号</th><th>用户名</th><th>处理</th></tr></thead><tbody><tr v-for="row in preview.rows" :key="row.row_number"><td>{{ row.row_number }}</td><td>{{ row.display_name }}</td><td>{{ row.student_number }}</td><td>{{ row.username }}</td><td>{{ row.action === 'create' ? '新建账号' : '加入班级' }}</td></tr></tbody></table></div>
        <button class="button primary" :disabled="!preview.can_confirm || saving" @click="confirmImport">确认导入</button>
      </div>
    </section>

    <section v-if="resetTarget" class="card panel reset-panel">
      <h2>重置 {{ resetTarget.display_name }} 的密码</h2>
      <form class="actions" @submit.prevent="submitReset"><input v-model="resetPassword" type="password" autocomplete="new-password" placeholder="输入新密码" required /><button class="button primary" :disabled="saving">确认重置</button><button class="button ghost" type="button" @click="resetTarget = null">取消</button></form>
    </section>

    <section class="card panel">
      <div class="filters"><select v-model.number="selectedClassId" @change="loadStudents"><option :value="0">全部班级</option><option v-for="item in classes" :key="item.id" :value="item.id">{{ item.name }}</option></select><input v-model="search" placeholder="搜索姓名、学号或用户名" @keyup.enter="loadStudents" /><button class="button ghost" @click="loadStudents">查询</button></div>
      <div class="table-wrap"><table class="data-table"><thead><tr><th>学生</th><th>学号</th><th>班级</th><th>状态</th><th>微信小程序</th><th>操作</th></tr></thead><tbody>
        <tr v-for="student in students" :key="student.id"><td><strong>{{ student.display_name }}</strong><br /><small>{{ student.username }}</small></td><td>{{ student.student_number }}</td><td>{{ student.classes.map((item) => item.name).join('、') || '—' }}</td><td><span class="status" :class="{ off: student.status !== 'active' }">{{ student.status === 'active' ? '启用' : '停用' }}</span></td><td><span class="status" :class="{ off: !student.wechat_bound }">{{ student.wechat_bound ? '已绑定' : '未绑定' }}</span><small v-if="student.wechat_last_login_at"><br />最近登录 {{ new Date(student.wechat_last_login_at).toLocaleString('zh-CN', { hour12: false }) }}</small></td><td><div class="actions"><button class="button ghost" @click="openReset(student)">重置密码</button><button v-if="student.wechat_bound" class="button ghost" :disabled="saving" @click="unbindWechat(student)">解除微信</button><button class="button" :class="student.status === 'active' ? 'danger' : 'ghost'" :disabled="saving" @click="toggleStatus(student)">{{ student.status === 'active' ? '停用' : '启用' }}</button><button v-if="auth.user?.role === 'admin'" class="button danger" :disabled="saving" @click="removeStudent(student)">删除</button></div></td></tr>
        <tr v-if="!loading && !students.length"><td colspan="6" class="muted">暂无学生数据。</td></tr>
      </tbody></table></div>
    </section>
  </ManagementShell>
</template>

<style scoped>
.card { margin-bottom: 24px; }
.import-panel h2, .reset-panel h2 { margin-top: 0; }
.import-panel > .actions { margin-top: 18px; }
.preview { margin-top: 22px; }
.preview > .button { margin-top: 16px; }
.error-list { color: #923b27; line-height: 1.7; }
.reset-panel input, .filters input, .filters select { border: 1px solid #bfd0db; border-radius: 9px; padding: 10px 12px; font: inherit; }
.filters { display: grid; grid-template-columns: 220px 1fr auto; gap: 10px; margin-bottom: 18px; }
.data-table .button { padding: 7px 9px; font-size: 12px; }
small { color: #718697; }
@media (max-width: 680px) { .filters { grid-template-columns: 1fr; } }
</style>
