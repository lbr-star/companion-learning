<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import AppShell from '../components/AppShell.vue'
import { studentLocale } from '../i18n/studentLocale'
import CourseCatalogSelector from '../components/CourseCatalogSelector.vue'
import { ApiError } from '../api/client'
import { learningApi, type Course } from '../api/learning'
import {
  prestudyApi,
  type PreviewPublication,
  type PreviewRoster,
  type PreviewTask,
  type PreviewTaskPayload,
} from '../api/prestudy'
import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()
const tasks = ref<PreviewTask[]>([])
const courses = ref<Course[]>([])
const loading = ref(true)
const saving = ref(false)
const message = ref('')
const errorMessage = ref('')
const showForm = ref(false)
const editingId = ref<number | null>(null)
const addingClasses = ref(false)
const locked = ref(false)
const assignedClasses = ref<PreviewPublication[]>([])
const classIds = ref<number[]>([])
const selected = ref<PreviewTask | null>(null)
const roster = ref<PreviewRoster | null>(null)
const rosterUpdatedAt = ref<Date | null>(null)
const courseFilter = ref(0)
const statusFilter = ref('')
const rosterFilter = ref<'all' | 'not_started' | 'in_progress' | 'completed' | 'question'>('all')
let rosterTimer: number | undefined
let autosaveTimer: number | undefined
let sessionStartedAt = 0

const isManager = computed(() => auth.user?.role === 'admin' || auth.user?.role === 'teacher')
const selectedCourse = computed(() => courses.value.find((item) => item.id === form.course) ?? null)
const availableClasses = computed(() => (selectedCourse.value?.classes ?? []).filter(group =>
  group.is_active !== false && !assignedClasses.value.some(p => p.learning_class_id === group.id),
))
function publications(task: PreviewTask) {
  return task.publications ?? [task]
}
function matchingClasses(task: PreviewTask) {
  return publications(task).filter(p => !statusFilter.value || p.status === statusFilter.value)
}
function activeTask(task: PreviewTask) {
  const published = publications(task).find(p => p.status === 'published')
  return published ? { ...task, ...published } : task
}
function draftNames(task: PreviewTask) {
  const groups = courses.value.find(c => c.id === task.course_id)?.classes ?? []
  return task.draft_class_ids?.map(id => groups.find(g => g.id === id)?.name ?? '班级已解绑').join('、')
    ?? task.learning_class_name
}
const visibleTasks = computed(() => tasks.value.filter((item) => (
  (!courseFilter.value || item.course_id === courseFilter.value)
  && matchingClasses(item).length
)))
const visibleRosterItems = computed(() => (roster.value?.items ?? []).filter((item) => {
  if (rosterFilter.value === 'not_started') return !item.record
  if (rosterFilter.value === 'in_progress') return item.record?.status === 'in_progress'
  if (rosterFilter.value === 'completed') return item.record?.status === 'completed'
  if (rosterFilter.value === 'question') return Boolean(item.record?.question)
  return true
}))

const form = reactive({
  course: 0,
  knowledge_point: 0,
  title: '',
  instructions: '',
  resource_url: '',
  estimated_minutes: 20,
  due_at: '',
  status: 'draft' as PreviewTaskPayload['status'],
})

const progressDraft = reactive({
  progress: 0,
  learning_note: '',
  question: '',
  difficulty: 0,
})

function errorText(error: unknown) {
  if (!(error instanceof ApiError)) return '操作失败，请稍后重试'
  const detail = Object.values(error.details)[0]
  return Array.isArray(detail) ? String(detail[0]) : error.message
}

function dateText(value: string | null) {
  return value ? new Date(value).toLocaleString(studentLocale.value, { hour12: false }) : '不限时'
}

function toLocalInput(value: string | null) {
  if (!value) return ''
  const date = new Date(value)
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000)
  return local.toISOString().slice(0, 16)
}

function durationText(seconds: number) {
  if (!seconds) return '0 分钟'
  if (seconds < 3600) return `${Math.max(1, Math.round(seconds / 60))} 分钟`
  return `${Math.floor(seconds / 3600)} 小时 ${Math.round((seconds % 3600) / 60)} 分钟`
}

function statusText(status: PreviewTask['status']) {
  return status === 'draft' ? '草稿' : status === 'published' ? '已发布' : '已关闭'
}

async function load() {
  loading.value = true
  errorMessage.value = ''
  try {
    const taskData = await prestudyApi.tasks(isManager.value)
    tasks.value = taskData.items
    if (isManager.value) courses.value = (await learningApi.courses()).items
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    loading.value = false
  }
}

function courseChanged() {
  classIds.value = availableClasses.value.length === 1 ? [availableClasses.value[0]!.id] : []
  form.knowledge_point = 0
}

async function newTask() {
  editingId.value = null
  addingClasses.value = locked.value = false
  assignedClasses.value = []
  message.value = errorMessage.value = ''
  const course = courses.value.find(c => c.id === courseFilter.value) ?? courses.value[0]
  Object.assign(form, {
    course: course?.id ?? 0,
    knowledge_point: 0,
    title: '', instructions: '', resource_url: '', estimated_minutes: 20,
    due_at: '', status: 'draft',
  })
  courseChanged()
  selected.value = null
  roster.value = null
  showForm.value = true
}

function editTask(task: PreviewTask, append = false) {
  const item = activeTask(task)
  message.value = errorMessage.value = ''
  locked.value = item.status !== 'draft'
  addingClasses.value = append
  assignedClasses.value = locked.value ? publications(item) : []
  classIds.value = locked.value ? [] : [...(item.draft_class_ids ?? [item.learning_class_id])]
  editingId.value = item.id
  Object.assign(form, {
    course: item.course_id,
    knowledge_point: item.knowledge_point_id ?? 0,
    title: item.title,
    instructions: item.instructions,
    resource_url: item.resource_url,
    estimated_minutes: item.estimated_minutes,
    due_at: toLocalInput(item.due_at),
    status: item.status,
  })
  if (!locked.value) {
    const validIds = classIds.value.filter(id => availableClasses.value.some(c => c.id === id))
    if (validIds.length !== classIds.value.length) {
      classIds.value = validIds
      errorMessage.value = '草稿中有班级已停用或解绑，请重新核对发布班级。'
    }
  }
  selected.value = null
  roster.value = null
  showForm.value = true
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

async function saveTask() {
  if (saving.value) return
  if ((!locked.value || addingClasses.value) && !classIds.value.length) {
    errorMessage.value = '请至少选择一个班级'
    return
  }
  saving.value = true
  message.value = errorMessage.value = ''
  try {
    if (addingClasses.value && editingId.value) {
      const result = await prestudyApi.publishToClasses(editingId.value, classIds.value)
      message.value = result.published_class_ids.length
        ? `已追加发布到 ${result.published_class_ids.length} 个班级` : '所选班级已有这份预习'
      statusFilter.value = ''
      showForm.value = false
      await load()
      return
    }
    const payload: PreviewTaskPayload = {
      course: form.course,
      ...(!locked.value ? { class_ids: classIds.value } : {}),
      knowledge_point: form.knowledge_point || null,
      title: form.title.trim(),
      instructions: form.instructions.trim(),
      resource_url: form.resource_url.trim(),
      estimated_minutes: form.estimated_minutes,
      due_at: form.due_at ? new Date(form.due_at).toISOString() : null,
      status: form.status,
    }
    if (editingId.value) await prestudyApi.updateTask(editingId.value, payload)
    else await prestudyApi.createTask(payload)
    message.value = locked.value ? '预习内容已更新' : form.status === 'published'
      ? `已发布到 ${classIds.value.length} 个班级` : '预习草稿已保存'
    statusFilter.value = ''
    if (courseFilter.value) courseFilter.value = form.course
    showForm.value = false
    await load()
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

async function closeTask(item: PreviewTask, publication: PreviewPublication) {
  const target = item.status === 'draft' ? '草稿' : publication.learning_class_name
  if (saving.value || !window.confirm(`确定关闭「${item.title}」（${target}）吗？关闭后不能重新开放。`)) return
  saving.value = true
  try {
    await prestudyApi.closeTask(publication.id)
    message.value = item.status === 'draft' ? '预习草稿已关闭' : `已关闭 ${target} 的预习`
    await load()
  } catch (error) { errorMessage.value = errorText(error) }
  finally { saving.value = false }
}

let rosterRequest = 0
async function loadRoster(showError = true) {
  if (!selected.value || !isManager.value) return
  const requestId = ++rosterRequest
  const taskId = selected.value.id
  try {
    const data = await prestudyApi.records(taskId)
    if (requestId !== rosterRequest || selected.value?.id !== taskId) return
    roster.value = data
    rosterUpdatedAt.value = new Date()
  } catch (error) {
    if (showError && requestId === rosterRequest && selected.value?.id === taskId) errorMessage.value = errorText(error)
  }
}

async function openRoster(item: PreviewTask, publication: PreviewPublication) {
  selected.value = { ...item, ...publication }
  message.value = errorMessage.value = ''
  showForm.value = false
  roster.value = null
  rosterUpdatedAt.value = null
  rosterFilter.value = 'all'
  await loadRoster()
}

function switchRoster(event: Event) {
  const id = Number((event.target as HTMLSelectElement).value)
  const task = selected.value
  const publication = task?.publications?.find(p => p.id === id)
  if (task && publication) void openRoster(task, publication)
}

async function openPreview(item: PreviewTask) {
  selected.value = item
  const record = item.my_record
  Object.assign(progressDraft, {
    progress: record?.progress ?? 0,
    learning_note: record?.learning_note ?? '',
    question: record?.question ?? '',
    difficulty: record?.difficulty ?? 0,
  })
  sessionStartedAt = Date.now()
  message.value = ''
  errorMessage.value = ''
  if (!record && item.can_update) await persistProgress(false)
}

async function persistProgress(showMessage = true) {
  if (!selected.value || !selected.value.can_update || saving.value) return
  saving.value = true
  try {
    const now = Date.now()
    const sessionSeconds = sessionStartedAt ? Math.min(3600, Math.max(0, Math.floor((now - sessionStartedAt) / 1000))) : 0
    const record = await prestudyApi.saveProgress(selected.value.id, {
      progress: progressDraft.progress,
      learning_note: progressDraft.learning_note.trim(),
      question: progressDraft.question.trim(),
      difficulty: progressDraft.difficulty || null,
      session_seconds: sessionSeconds,
    })
    sessionStartedAt = now
    selected.value.my_record = record
    const item = tasks.value.find((task) => task.id === selected.value?.id)
    if (item) item.my_record = record
    if (showMessage) message.value = record.status === 'completed' ? '预习已完成，老师已收到数据' : '预习进度已保存，老师可以查看'
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally { saving.value = false }
}

async function completePreview() {
  progressDraft.progress = 100
  await persistProgress()
}

async function leavePreview() {
  if (selected.value?.can_update) await persistProgress(false)
  selected.value = null
  sessionStartedAt = 0
}

onMounted(async () => {
  await load()
  rosterTimer = window.setInterval(() => {
    if (document.visibilityState === 'visible' && selected.value && isManager.value) loadRoster(false)
  }, 30_000)
  autosaveTimer = window.setInterval(() => {
    if (
      document.visibilityState === 'visible'
      && selected.value?.can_update
      && !isManager.value
      && !saving.value
    ) void persistProgress(false)
  }, 60_000)
})

onUnmounted(() => {
  if (rosterTimer) window.clearInterval(rosterTimer)
  if (autosaveTimer) window.clearInterval(autosaveTimer)
})
</script>

<template>
  <AppShell :title="isManager ? '预习管理' : '我的预习'" :subtitle="isManager ? '发布课前任务、接收学生预习数据并导出分析' : '完成课前学习、记录笔记和疑问'">
    <div class="prestudy-main">
      <header class="page-heading">
        <div><p class="eyebrow">课前学情准备</p><h1 class="page-title">{{ isManager ? '预习管理' : '我的预习' }}</h1><p class="muted">{{ isManager ? '及时掌握学生的进度、用时、笔记与疑问，为课堂教学做好准备。' : '按要求完成预习，学习数据会同步给老师。' }}</p></div>
        <button v-if="isManager && !showForm && !selected" class="button primary" @click="newTask">发布预习</button>
      </header>
      <p v-if="message" class="success" role="status">{{ message }}</p>
      <p v-if="errorMessage" class="notice" role="alert">{{ errorMessage }}</p>

      <form v-if="isManager && showForm" class="card panel form-grid" @submit.prevent="saveTask">
        <h2 class="form-field full panel-title">{{ addingClasses ? '追加发布 · ' + form.title : editingId ? '编辑预习' : '发布预习' }}</h2>
        <div v-if="!addingClasses" class="form-field"><label>课程</label><select v-model.number="form.course" required :disabled="locked" @change="courseChanged"><option :value="0" disabled>请选择</option><option v-for="course in courses" :key="course.id" :value="course.id">{{ course.name }}</option></select></div>
        <div v-if="!locked" class="form-field"><label>状态</label><select v-model="form.status"><option value="draft">保存草稿</option><option value="published">立即发布</option></select></div>
        <fieldset v-if="!locked || addingClasses" class="form-field full class-picker">
          <legend>{{ addingClasses ? '追加班级' : '发布班级' }} · 已选 {{ classIds.length }} 个班</legend>
          <div v-if="addingClasses" class="muted">
            {{ selectedCourse?.name }} · 截止 {{ dateText(form.due_at) }}<br />
            已有任务的班级：{{ assignedClasses.map(p => p.learning_class_name).join('、') }}
          </div>
          <div v-if="availableClasses.length" class="actions">
            <button class="button ghost compact" type="button" @click="classIds = availableClasses.map(c => c.id)">全选</button>
            <button class="button ghost compact" type="button" @click="classIds = []">清空</button>
          </div>
          <div v-if="availableClasses.length" class="class-options">
            <label v-for="group in availableClasses" :key="group.id" :class="{ checked: classIds.includes(group.id) }">
              <input v-model="classIds" type="checkbox" :value="group.id" />
              <span>{{ group.name }} <small>{{ group.code }}</small></span>
            </label>
          </div>
          <small v-else class="muted">{{ addingClasses ? '该课程没有可追加的班级。' : '请先为这门课程绑定启用中的班级。' }}</small>
          <small v-if="form.status === 'published' && form.due_at && new Date(form.due_at).getTime() <= Date.now()" class="deadline-note">截止时间已过，发布后学生可以查看，但不能提交预习进度。</small>
        </fieldset>
        <template v-if="!addingClasses">
        <CourseCatalogSelector v-if="!locked" v-model="form.knowledge_point" :course-id="form.course" :required="form.status === 'published'" />
        <div v-else class="form-field full locked-catalog">
          <strong>适用班级：{{ assignedClasses.map(p => p.learning_class_name).join('、') }}</strong>
          <span>修改内容、资料或截止时间会同步到以上班级。已关闭的班级仍保持关闭。</span>
        </div>

        <div class="form-field full"><label>预习标题</label><input v-model="form.title" maxlength="160" required placeholder="例如：阅读第一章并梳理核心概念" /></div>
        <div class="form-field full"><label>预习内容与要求</label><textarea v-model="form.instructions" rows="7" maxlength="10000" required placeholder="写明阅读范围、观看内容、思考问题和完成标准" /></div>
        <div class="form-field full"><label>学习资料链接（可选）</label><input v-model="form.resource_url" type="url" maxlength="500" placeholder="https://..." /></div>
        <div class="form-field"><label>建议时长（分钟）</label><input v-model.number="form.estimated_minutes" type="number" min="1" max="600" required /></div>
        <div class="form-field"><label>截止时间</label><input v-model="form.due_at" type="datetime-local" /></div>
        </template>
        <div class="actions form-field full">
          <button class="button primary" :disabled="saving || ((!locked || addingClasses) && !classIds.length)">
            {{ saving ? '保存中…' : addingClasses || (!locked && form.status === 'published') ? '发布到 ' + classIds.length + ' 个班级' : locked ? '保存修改' : '保存草稿' }}
          </button>
          <button class="button ghost" type="button" :disabled="saving" @click="showForm = false; errorMessage = ''">取消</button>
        </div>
      </form>

      <div v-if="isManager && selected && !roster" class="actions"><span v-if="!errorMessage">正在加载班级数据…</span><button class="button ghost" @click="selected = null">返回列表</button></div>
      <section v-if="isManager && selected && roster" class="card roster-panel">
        <div class="roster-head"><div><p class="eyebrow">班级预习数据</p><h2>{{ selected.title }}</h2><p>{{ selected.catalog_path?.display_name || '待补充三级知识点' }}</p><p>{{ selected.course_name }} · {{ selected.learning_class_name }} · 数据每 30 秒自动更新<span v-if="rosterUpdatedAt"> · {{ rosterUpdatedAt.toLocaleTimeString(studentLocale, { hour12: false }) }}</span></p></div><div class="actions"><button class="button ghost compact" @click="loadRoster()">刷新数据</button><a class="button primary compact" :href="prestudyApi.exportUrl(selected.id)">导出 Excel</a><button class="button ghost compact" @click="selected = null; roster = null">返回列表</button></div></div>
        <div class="roster-stats"><span><small>班级人数</small><strong>{{ roster.student_count }}</strong></span><span><small>未开始</small><strong>{{ roster.not_started_count }}</strong></span><span><small>进行中</small><strong>{{ roster.started_count - roster.completed_count }}</strong></span><span><small>已完成</small><strong>{{ roster.completed_count }}</strong></span><span><small>全班平均进度</small><strong>{{ roster.average_progress }}%</strong></span><span><small>平均学习时长</small><strong>{{ durationText(roster.average_duration_seconds) }}</strong></span><span><small>平均难度</small><strong>{{ roster.average_difficulty ?? '—' }}</strong></span><span><small>有疑问</small><strong>{{ roster.question_count }}</strong></span></div>
        <div class="roster-filter"><label v-if="publications(selected).length > 1">查看班级
          <select :value="selected.id" @change="switchRoster"><option v-for="p in publications(selected)" :key="p.id" :value="p.id">{{ p.learning_class_name }} · {{ statusText(p.status) }}</option></select>
        </label><label>筛选学生<select v-model="rosterFilter"><option value="all">全部学生</option><option value="not_started">未开始</option><option value="in_progress">进行中</option><option value="completed">已完成</option><option value="question">有疑问</option></select></label><span>当前显示 {{ visibleRosterItems.length }} 人</span></div>
        <div class="table-wrap"><table class="data-table"><thead><tr><th>学生</th><th>状态 / 进度</th><th>用时 / 难度</th><th>预习笔记</th><th>存在疑问</th><th>最后更新</th></tr></thead><tbody>
          <tr v-for="row in visibleRosterItems" :key="row.student_id"><td><strong>{{ row.student_name }}</strong><br /><small>{{ row.student_number }}</small></td><td><span class="status" :class="{ off: !row.record }">{{ row.record?.status_label || '未开始' }}</span><div class="mini-progress"><i :style="{ width: `${row.record?.progress ?? 0}%` }" /></div><small>{{ row.record?.progress ?? 0 }}%</small></td><td>{{ row.record ? durationText(row.record.duration_seconds) : '—' }}<br /><small>{{ row.record?.difficulty ? `难度 ${row.record.difficulty}/5` : '未评价难度' }}</small></td><td class="text-cell">{{ row.record?.learning_note || '—' }}</td><td class="text-cell question-cell">{{ row.record?.question || '—' }}</td><td>{{ row.record ? dateText(row.record.updated_at) : '—' }}</td></tr>
          <tr v-if="!visibleRosterItems.length"><td colspan="6" class="muted">当前筛选条件下没有学生。</td></tr>
        </tbody></table></div>
      </section>

      <section v-if="!isManager && selected" class="student-panel">
        <article class="card task-detail"><div class="section-heading"><div><p class="eyebrow">{{ selected.course_name }}</p><h2>{{ selected.title }}</h2><p class="muted">{{ selected.catalog_path?.display_name || '待补充三级知识点' }}</p><p class="muted">{{ selected.learning_class_name }} · 建议 {{ selected.estimated_minutes }} 分钟 · 截止 {{ dateText(selected.due_at) }}</p></div><button class="button ghost compact" @click="leavePreview">保存并返回</button></div><div class="instructions">{{ selected.instructions }}</div><a v-if="selected.resource_url" class="resource-link" :href="selected.resource_url" target="_blank" rel="noopener noreferrer">打开老师提供的学习资料 →</a></article>
        <form class="card panel progress-form" @submit.prevent="persistProgress()"><div class="progress-heading"><div><h3>我的预习反馈</h3><p>保存后老师即可看到最新数据</p></div><strong>{{ progressDraft.progress }}%</strong></div><label class="range-label">完成进度<input v-model.number="progressDraft.progress" type="range" min="0" max="100" step="5" :disabled="!selected.can_update" /></label><div class="form-grid"><div class="form-field full"><label>预习笔记</label><textarea v-model="progressDraft.learning_note" maxlength="10000" rows="6" :disabled="!selected.can_update" placeholder="记录学到的概念、方法或自己的理解" /></div><div class="form-field full"><label>还存在什么疑问？</label><textarea v-model="progressDraft.question" maxlength="5000" rows="4" :disabled="!selected.can_update" placeholder="老师会在课前看到，可以留空" /></div><div class="form-field"><label>难度感受</label><select v-model.number="progressDraft.difficulty" :disabled="!selected.can_update"><option :value="0">暂不评价</option><option :value="1">1 - 很容易</option><option :value="2">2 - 较容易</option><option :value="3">3 - 适中</option><option :value="4">4 - 较难</option><option :value="5">5 - 很难</option></select></div><div v-if="selected.my_record" class="record-meta"><span>累计用时</span><strong>{{ durationText(selected.my_record.duration_seconds) }}</strong></div></div><div v-if="selected.can_update" class="actions"><button class="button ghost" type="submit" :disabled="saving">保存进度</button><button class="button primary" type="button" :disabled="saving" @click="completePreview">标记为已完成</button></div><p v-else class="muted">该预习已关闭或超过截止时间，当前数据仅可查看。</p></form>
      </section>

      <template v-if="!selected && !showForm">
        <div v-if="isManager" class="filter-bar"><select v-model.number="courseFilter"><option :value="0">全部课程</option><option v-for="course in courses" :key="course.id" :value="course.id">{{ course.name }}</option></select><select v-model="statusFilter"><option value="">全部状态</option><option value="draft">草稿</option><option value="published">已发布</option><option value="closed">已关闭</option></select></div>
        <section class="card table-wrap"><p v-if="loading" class="muted loading-text">正在加载预习任务…</p><table v-else class="data-table"><thead><tr><th>预习任务</th><th>课程 / 班级</th><th>截止与建议时长</th><th>{{ isManager ? '班级进度' : '我的进度' }}</th><th>操作</th></tr></thead><tbody>
          <tr v-for="item in visibleTasks" :key="item.id">
            <td><strong>{{ item.title }}</strong><br /><small :class="{ 'missing-link': !item.catalog_path }">{{ item.catalog_path?.display_name || '待补充三级知识点' }}</small></td>
            <td>{{ item.course_name }}<br /><small>{{ item.status === 'draft' ? draftNames(item) : publications(item).length > 1 ? publications(item).length + ' 个班级' : item.learning_class_name }}</small></td>
            <td>{{ dateText(item.due_at) }}<br /><small>建议 {{ item.estimated_minutes }} 分钟</small></td>
            <template v-if="isManager">
              <td>
                <span v-if="item.status === 'draft'" class="status off">草稿</span>
                <template v-else>
                  <div v-for="p in matchingClasses(item)" :key="p.id" class="class-progress">
                    <div><strong>{{ p.learning_class_name }}</strong> <span class="status" :class="{ off: p.status !== 'published' }">{{ statusText(p.status) }}</span></div>
                    <small>{{ p.completed_count }}/{{ p.student_count }} 完成 · 平均 {{ Math.round(p.average_progress || 0) }}%<template v-if="p.question_count"> · {{ p.question_count }} 人有疑问</template></small>
                    <div class="actions">
                      <button class="button ghost compact" @click="openRoster(item, p)">查看数据</button>
                      <a class="button ghost compact" :href="prestudyApi.exportUrl(p.id)">导出</a>
                      <button v-if="p.status === 'published'" class="button danger compact" :disabled="saving" @click="closeTask(item, p)">关闭该班</button>
                    </div>
                  </div>
                </template>
              </td>
              <td><div class="actions">
                <button v-if="activeTask(item).status === 'published'" class="button primary compact" @click="editTask(item, true)">追加班级</button>
                <button class="button ghost compact" @click="editTask(item)">{{ item.status === 'draft' ? '编辑 / 发布' : '编辑' }}</button>
                <button v-if="item.status === 'draft'" class="button danger compact" :disabled="saving" @click="closeTask(item, item)">关闭</button>
              </div></td>
            </template>
            <template v-else>
              <td><span class="status" :class="{ off: !item.my_record }">{{ item.my_record?.status_label || '未开始' }}</span><br /><small>{{ item.my_record?.progress ?? 0 }}%<template v-if="item.my_record"> · {{ durationText(item.my_record.duration_seconds) }}</template></small></td>
              <td><button class="button primary compact" @click="openPreview(item)">{{ item.my_record ? '继续预习' : '开始预习' }}</button></td>
            </template>
          </tr>
          <tr v-if="!visibleTasks.length"><td colspan="5" class="muted">暂无可访问的预习任务。</td></tr>
        </tbody></table></section>
      </template>
    </div>
  </AppShell>
</template>

<style scoped>
.panel-title { margin: 0; font-size: 18px; }
.class-picker { margin: 0; padding: 14px; min-width: 0; border: 1px solid #dbe1eb; border-radius: 12px; gap: 12px; }
.class-picker legend { padding: 0 6px; font-weight: 700; }
.class-options { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(205px, 100%), 1fr)); gap: 8px; }
.class-options label { display: flex; align-items: center; gap: 9px; padding: 12px; border: 1px solid #e2e8f0; border-radius: 10px; cursor: pointer; overflow-wrap: anywhere; }
.class-options .checked { background: #eef3ff; border-color: #829afa; color: #2548ab; }
.class-options input { flex: none; width: 16px; height: 16px; margin: 0; accent-color: #365dde; }
.class-options small { font-weight: 400; color: #66758b; }
.deadline-note { color: #945300; }
.class-progress { display: grid; gap: 6px; min-width: 210px; }
.class-progress + .class-progress { margin-top: 12px; padding-top: 12px; border-top: 1px solid #e7ebf3; }
.roster-panel .roster-filter { flex-wrap: wrap; }
.page-heading,.section-heading{display:flex;align-items:flex-end;justify-content:space-between;gap:20px;margin-bottom:26px}.page-heading .muted{margin:0}.card{margin-bottom:22px}.compact{min-height:34px;padding:7px 10px;font-size:11px}.actions a.button{display:inline-flex;align-items:center;text-decoration:none}.filter-bar{display:flex;justify-content:flex-end;gap:10px;margin-bottom:12px}.filter-bar select{min-width:150px;border:1px solid #dbe1eb;border-radius:9px;padding:9px 11px;background:#fff}.loading-text{padding:22px}.locked-catalog{display:grid;gap:5px;padding:14px;border:1px solid #f0dca8;border-radius:11px;color:#76571c;background:#fff8e8}.locked-catalog span{font-size:11px}.roster-panel{overflow:hidden}.roster-head{display:flex;align-items:flex-start;justify-content:space-between;gap:20px;padding:22px 24px 14px}.roster-head h2{margin:5px 0}.roster-head p{margin:0;color:#7b8799;font-size:11px}.roster-stats{display:grid;grid-template-columns:repeat(4,1fr);gap:1px;margin:0 24px 14px;overflow:hidden;border:1px solid #e7ebf3;border-radius:12px;background:#e7ebf3}.roster-stats span{display:grid;gap:4px;padding:13px;background:#f8f9fc}.roster-stats small{color:#8a96aa;font-size:10px}.roster-stats strong{font-size:19px}.roster-filter{display:flex;align-items:end;justify-content:space-between;gap:16px;margin:0 24px 14px}.roster-filter label{display:grid;gap:5px;color:#66758b;font-size:11px;font-weight:700}.roster-filter select{min-width:160px;padding:8px 10px;border:1px solid #dbe1eb;border-radius:9px;background:#fff}.roster-filter span{color:#8a96aa;font-size:11px}.roster-panel .table-wrap{padding:0 24px 24px}.data-table small{color:#8290a3}.data-table .missing-link{color:#a36213;font-weight:700}.text-cell{max-width:250px;white-space:pre-wrap;line-height:1.6}.question-cell{color:#8c5d20}.mini-progress{width:100px;height:5px;margin:8px 0 4px;overflow:hidden;border-radius:4px;background:#edf0f5}.mini-progress i{display:block;height:100%;border-radius:4px;background:#5269db}.student-panel{display:grid;grid-template-columns:minmax(0,.9fr) minmax(0,1.1fr);gap:18px}.task-detail{padding:24px}.task-detail h2{margin:5px 0 8px}.instructions{padding:18px;border-radius:12px;background:#f7f9fc;white-space:pre-wrap;line-height:1.8}.resource-link{display:inline-flex;margin-top:18px;color:#2f54eb;font-weight:700;text-decoration:none}.progress-heading{display:flex;align-items:center;justify-content:space-between}.progress-heading h3{margin:0}.progress-heading p{margin:5px 0 0;color:#8a96aa;font-size:11px}.progress-heading strong{color:#188b72;font-size:32px}.range-label{display:grid;gap:10px;margin:20px 0;font-weight:700}.range-label input{width:100%;accent-color:#188b72}.record-meta{display:grid;align-content:center;padding:10px 14px;border-radius:10px;background:#f4f7fb}.record-meta span{color:#8a96aa;font-size:10px}.record-meta strong{margin-top:4px}.progress-form .actions{margin-top:18px}@media(max-width:1050px){.student-panel{grid-template-columns:1fr}.roster-stats{grid-template-columns:repeat(2,1fr)}}@media(max-width:720px){.page-heading,.section-heading,.roster-head{align-items:stretch;flex-direction:column}.filter-bar{justify-content:stretch}.filter-bar select{width:50%}.roster-stats{grid-template-columns:1fr 1fr}.roster-filter{align-items:stretch;flex-direction:column}.roster-panel .table-wrap{padding:0 14px 18px}}
</style>

