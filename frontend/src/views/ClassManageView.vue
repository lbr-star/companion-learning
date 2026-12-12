<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import ManagementShell from '../components/ManagementShell.vue'
import { ApiError } from '../api/client'
import { learningApi, type LearningClass, type Teacher } from '../api/learning'
import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()
const items = ref<LearningClass[]>([])
const teachers = ref<Teacher[]>([])
const loading = ref(true)
const saving = ref(false)
const showForm = ref(false)
const editingId = ref<number | null>(null)
const message = ref('')
const errorMessage = ref('')
const form = reactive({ code: '', name: '', academic_year: '', owner_id: 0, is_active: true })

function errorText(error: unknown) {
  if (!(error instanceof ApiError)) return '操作失败，请稍后重试'
  const detail = Object.values(error.details)[0]
  return Array.isArray(detail) ? String(detail[0]) : error.message
}

async function load() {
  loading.value = true
  errorMessage.value = ''
  try {
    const data = await learningApi.classes(true)
    items.value = data.items
    if (auth.user?.role === 'admin') teachers.value = await learningApi.teachers()
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    loading.value = false
  }
}

function resetForm() {
  editingId.value = null
  Object.assign(form, { code: '', name: '', academic_year: '', owner_id: teachers.value[0]?.id ?? 0, is_active: true })
  showForm.value = true
  message.value = ''
  errorMessage.value = ''
}

function edit(item: LearningClass) {
  editingId.value = item.id
  Object.assign(form, {
    code: item.code, name: item.name, academic_year: item.academic_year,
    owner_id: item.owner_id, is_active: item.is_active,
  })
  showForm.value = true
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

async function submit() {
  saving.value = true
  errorMessage.value = ''
  message.value = ''
  try {
    const payload = {
      code: form.code.trim(), name: form.name.trim(), academic_year: form.academic_year.trim(),
      is_active: form.is_active,
      ...(auth.user?.role === 'admin' ? { owner_id: form.owner_id } : {}),
    }
    if (editingId.value) await learningApi.updateClass(editingId.value, payload)
    else await learningApi.createClass(payload)
    message.value = editingId.value ? '班级已更新' : '班级已创建'
    showForm.value = false
    await load()
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

async function toggle(item: LearningClass) {
  errorMessage.value = ''
  try {
    if (item.is_active) await learningApi.disableClass(item.id)
    else await learningApi.updateClass(item.id, { is_active: true })
    message.value = item.is_active ? '班级已停用' : '班级已启用'
    await load()
  } catch (error) {
    errorMessage.value = errorText(error)
  }
}

onMounted(load)
</script>

<template>
  <ManagementShell title="班级管理" description="创建班级、指定负责教师并控制班级状态。">
    <template #actions><button class="button primary" @click="resetForm">新建班级</button></template>
    <p v-if="message" class="success" role="status">{{ message }}</p>
    <p v-if="errorMessage" class="notice" role="alert">{{ errorMessage }}</p>
    <form v-if="showForm" class="card panel form-grid" @submit.prevent="submit">
      <div class="form-field"><label for="class-code">班级编号</label><input id="class-code" v-model="form.code" maxlength="32" required /></div>
      <div class="form-field"><label for="class-name">班级名称</label><input id="class-name" v-model="form.name" maxlength="100" required /></div>
      <div class="form-field"><label for="academic-year">学年</label><input id="academic-year" v-model="form.academic_year" placeholder="2026-2027" maxlength="20" required /></div>
      <div v-if="auth.user?.role === 'admin'" class="form-field"><label for="owner">负责教师</label><select id="owner" v-model.number="form.owner_id" required><option :value="0" disabled>请选择</option><option v-for="teacher in teachers" :key="teacher.id" :value="teacher.id">{{ teacher.display_name }}（{{ teacher.teacher_number }}）</option></select></div>
      <label class="form-field"><span>状态</span><select v-model="form.is_active"><option :value="true">启用</option><option :value="false">停用</option></select></label>
      <div class="actions form-field full"><button class="button primary" type="submit" :disabled="saving">{{ saving ? '保存中…' : '保存' }}</button><button class="button ghost" type="button" @click="showForm = false">取消</button></div>
    </form>
    <section class="card panel table-wrap">
      <p v-if="loading" class="muted">正在加载班级…</p>
      <table v-else class="data-table">
        <thead><tr><th>编号</th><th>班级</th><th>学年</th><th>教师</th><th>学生</th><th>状态</th><th>操作</th></tr></thead>
        <tbody>
          <tr v-for="item in items" :key="item.id"><td>{{ item.code }}</td><td>{{ item.name }}</td><td>{{ item.academic_year }}</td><td>{{ item.owner_name }}</td><td>{{ item.student_count }}</td><td><span class="status" :class="{ off: !item.is_active }">{{ item.is_active ? '启用' : '停用' }}</span></td><td><div class="actions"><button class="button ghost" @click="edit(item)">编辑</button><button class="button" :class="item.is_active ? 'danger' : 'ghost'" @click="toggle(item)">{{ item.is_active ? '停用' : '启用' }}</button></div></td></tr>
          <tr v-if="!items.length"><td colspan="7" class="muted">暂无班级，请先创建。</td></tr>
        </tbody>
      </table>
    </section>
  </ManagementShell>
</template>

<style scoped>
form { margin-bottom: 24px; }
.data-table .button { padding: 7px 10px; font-size: 13px; }
</style>
