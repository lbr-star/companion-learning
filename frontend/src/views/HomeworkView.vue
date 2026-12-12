<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import AppShell from '../components/AppShell.vue'
import { studentLocale } from '../i18n/studentLocale'
import { ApiError } from '../api/client'
import { homeworkApi, type Assignment, type AssignmentPayload, type SubmissionRoster } from '../api/homework'
import { learningApi, type Course, type KnowledgePoint } from '../api/learning'
import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()
const assignments = ref<Assignment[]>([])
const courses = ref<Course[]>([])
const points = ref<KnowledgePoint[]>([])
const loading = ref(true)
const saving = ref(false)
const message = ref('')
const errorMessage = ref('')
const showForm = ref(false)
const editingId = ref<number | null>(null)
const selectedAssignment = ref<Assignment | null>(null)
const roster = ref<SubmissionRoster | null>(null)
const gradeDrafts = reactive<Record<number, { score: string; feedback: string }>>({})
const selectedStudentIds = ref<number[]>([])
const commonScore = ref('')
const commonFeedback = ref('')
const submissionContent = ref('')
const submissionFile = ref<File | null>(null)
const form = reactive({
  course: 0,
  learning_class: 0,
  knowledge_point: 0,
  title: '',
  description: '',
  due_at: '',
  max_score: '100.00',
  status: 'draft' as AssignmentPayload['status'],
})

const isManager = computed(() => auth.user?.role === 'admin' || auth.user?.role === 'teacher')
const selectedCourse = computed(() => courses.value.find((item) => item.id === form.course) ?? null)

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

function fileSize(size: number) {
  return size < 1024 * 1024 ? `${Math.ceil(size / 1024)} KB` : `${(size / 1024 / 1024).toFixed(1)} MB`
}

async function load() {
  loading.value = true
  errorMessage.value = ''
  try {
    assignments.value = (await homeworkApi.assignments()).items
    if (isManager.value) courses.value = (await learningApi.courses()).items
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    loading.value = false
  }
}

async function loadPoints(courseId: number) {
  points.value = courseId ? (await learningApi.knowledgePoints(courseId)).items : []
}

async function courseChanged() {
  form.learning_class = selectedCourse.value?.classes[0]?.id ?? 0
  form.knowledge_point = 0
  try {
    await loadPoints(form.course)
  } catch (error) {
    errorMessage.value = errorText(error)
  }
}

async function newAssignment() {
  editingId.value = null
  const course = courses.value[0]
  Object.assign(form, {
    course: course?.id ?? 0,
    learning_class: course?.classes[0]?.id ?? 0,
    knowledge_point: 0,
    title: '', description: '', due_at: '', max_score: '100.00', status: 'draft',
  })
  points.value = []
  if (course) await loadPoints(course.id)
  showForm.value = true
  selectedAssignment.value = null
  roster.value = null
}

async function editAssignment(item: Assignment) {
  editingId.value = item.id
  Object.assign(form, {
    course: item.course_id,
    learning_class: item.learning_class_id,
    knowledge_point: item.knowledge_point_id ?? 0,
    title: item.title,
    description: item.description,
    due_at: toLocalInput(item.due_at),
    max_score: item.max_score,
    status: item.status,
  })
  await loadPoints(item.course_id)
  showForm.value = true
  selectedAssignment.value = null
  roster.value = null
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

async function saveAssignment() {
  saving.value = true
  errorMessage.value = ''
  try {
    const payload: AssignmentPayload = {
      course: form.course,
      learning_class: form.learning_class,
      knowledge_point: form.knowledge_point || null,
      title: form.title.trim(),
      description: form.description.trim(),
      due_at: form.due_at ? new Date(form.due_at).toISOString() : null,
      max_score: form.max_score,
      status: form.status,
    }
    if (editingId.value) await homeworkApi.updateAssignment(editingId.value, payload)
    else await homeworkApi.createAssignment(payload)
    message.value = editingId.value ? '作业已更新' : '作业已创建'
    showForm.value = false
    await load()
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

async function closeAssignment(item: Assignment) {
  if (!window.confirm(`确定关闭作业“${item.title}”吗？关闭后学生不能继续提交。`)) return
  try {
    await homeworkApi.closeAssignment(item.id)
    message.value = '作业已关闭'
    await load()
  } catch (error) {
    errorMessage.value = errorText(error)
  }
}

async function manageSubmissions(item: Assignment) {
  selectedAssignment.value = item
  showForm.value = false
  try {
    roster.value = await homeworkApi.submissions(item.id)
    selectedStudentIds.value = []
    commonScore.value = ''
    commonFeedback.value = ''
    for (const row of roster.value.items) {
      gradeDrafts[row.student_id] = {
        score: row.submission?.score ?? '',
        feedback: row.submission?.feedback ?? '',
      }
    }
  } catch (error) {
    errorMessage.value = errorText(error)
  }
}

const submittedRows = computed(() => roster.value?.items.filter((row) => row.submission) ?? [])
const allSubmittedSelected = computed(() => submittedRows.value.length > 0 && submittedRows.value.every((row) => selectedStudentIds.value.includes(row.student_id)))

function toggleAllSubmitted() {
  selectedStudentIds.value = allSubmittedSelected.value ? [] : submittedRows.value.map((row) => row.student_id)
}

function applyCommonGrade() {
  for (const studentId of selectedStudentIds.value) {
    if (!gradeDrafts[studentId]) continue
    if (commonScore.value) gradeDrafts[studentId].score = commonScore.value
    gradeDrafts[studentId].feedback = commonFeedback.value
  }
}

async function saveBatchGrades() {
  if (!selectedAssignment.value || !selectedStudentIds.value.length) {
    errorMessage.value = '请先选择需要批改的提交'
    return
  }
  const grades = selectedStudentIds.value.map((studentId) => ({
    student_id: studentId,
    score: gradeDrafts[studentId]?.score ?? '',
    feedback: gradeDrafts[studentId]?.feedback ?? '',
  }))
  if (grades.some((item) => !item.score)) {
    errorMessage.value = '所选学生都必须填写得分'
    return
  }
  saving.value = true
  errorMessage.value = ''
  try {
    const response = await homeworkApi.batchGrade(selectedAssignment.value.id, grades)
    message.value = `已完成 ${response.count} 份作业的批量批改`
    roster.value = await homeworkApi.submissions(selectedAssignment.value.id)
    selectedStudentIds.value = []
    await load()
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

async function saveGrade(studentId: number) {
  if (!selectedAssignment.value) return
  const draft = gradeDrafts[studentId]
  if (!draft?.score) {
    errorMessage.value = '请输入得分'
    return
  }
  saving.value = true
  try {
    await homeworkApi.grade(selectedAssignment.value.id, studentId, draft.score, draft.feedback)
    message.value = '批改结果已保存'
    roster.value = await homeworkApi.submissions(selectedAssignment.value.id)
    await load()
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

function openSubmission(item: Assignment) {
  selectedAssignment.value = item
  submissionContent.value = item.my_submission?.content ?? ''
  submissionFile.value = null
  message.value = ''
  errorMessage.value = ''
}

function chooseSubmissionFile(event: Event) {
  submissionFile.value = (event.target as HTMLInputElement).files?.[0] ?? null
}

async function submitHomework() {
  if (!selectedAssignment.value) return
  saving.value = true
  try {
    await homeworkApi.submit(selectedAssignment.value.id, submissionContent.value, submissionFile.value)
    message.value = '作业已提交，可以在截止前继续修改'
    selectedAssignment.value = null
    await load()
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

onMounted(load)
</script>

<template>
  <AppShell :title="isManager ? '作业管理' : '我的作业'" :subtitle="isManager ? '发布作业、跟踪提交并完成评分反馈' : '查看作业要求、提交答案并查看批改结果'">
    <div class="homework-main">
      <header class="page-heading">
        <div><p class="eyebrow">教学任务闭环</p><h1 class="page-title">{{ isManager ? '作业管理' : '我的作业' }}</h1><p class="muted">{{ isManager ? '发布作业、跟踪提交并完成评分反馈。' : '查看作业要求、提交答案并查看批改结果。' }}</p></div>
        <button v-if="isManager" class="button primary" @click="newAssignment">发布作业</button>
      </header>
      <p v-if="message" class="success" role="status">{{ message }}</p>
      <p v-if="errorMessage" class="notice" role="alert">{{ errorMessage }}</p>

      <form v-if="isManager && showForm" class="card panel form-grid" @submit.prevent="saveAssignment">
        <div class="form-field"><label>课程</label><select v-model.number="form.course" required @change="courseChanged"><option :value="0" disabled>请选择</option><option v-for="course in courses" :key="course.id" :value="course.id">{{ course.name }}</option></select></div>
        <div class="form-field"><label>发布班级</label><select v-model.number="form.learning_class" required><option :value="0" disabled>请选择</option><option v-for="item in selectedCourse?.classes ?? []" :key="item.id" :value="item.id">{{ item.name }}</option></select></div>
        <div class="form-field"><label>关联知识点</label><select v-model.number="form.knowledge_point"><option :value="0">不关联</option><option v-for="point in points" :key="point.id" :value="point.id">{{ point.title }}</option></select></div>
        <div class="form-field"><label>状态</label><select v-model="form.status"><option value="draft">草稿</option><option value="published">立即发布</option><option v-if="editingId" value="closed">关闭</option></select></div>
        <div class="form-field full"><label>作业标题</label><input v-model="form.title" maxlength="160" required /></div>
        <div class="form-field full"><label>作业要求</label><textarea v-model="form.description" rows="6" required /></div>
        <div class="form-field"><label>截止时间</label><input v-model="form.due_at" type="datetime-local" /></div>
        <div class="form-field"><label>满分</label><input v-model="form.max_score" type="number" min="0.01" step="0.01" required /></div>
        <div class="actions form-field full"><button class="button primary" :disabled="saving">{{ saving ? '保存中…' : '保存作业' }}</button><button class="button ghost" type="button" @click="showForm = false">取消</button></div>
      </form>

      <section v-if="isManager && selectedAssignment && roster" class="card panel roster-panel">
        <div class="section-heading"><div><h2>{{ selectedAssignment.title }} · 提交情况</h2><p class="muted">{{ roster.submitted_count }}/{{ roster.student_count }} 已提交，{{ roster.graded_count }} 已批改</p></div><button class="button ghost" @click="selectedAssignment = null; roster = null">返回列表</button></div>
        <div v-if="submittedRows.length" class="batch-bar"><strong>批量批改</strong><input v-model="commonScore" type="number" min="0" :max="selectedAssignment.max_score" step="0.01" placeholder="统一得分（可选）" /><input v-model="commonFeedback" placeholder="统一评语（可选）" /><button class="button ghost compact" type="button" :disabled="!selectedStudentIds.length" @click="applyCommonGrade">应用到所选</button><button class="button primary compact" type="button" :disabled="saving || !selectedStudentIds.length" @click="saveBatchGrades">保存所选 {{ selectedStudentIds.length }} 份</button></div>
        <div class="table-wrap"><table class="data-table"><thead><tr><th><input type="checkbox" :checked="allSubmittedSelected" aria-label="选择全部已提交学生" @change="toggleAllSubmitted" /></th><th>学生</th><th>提交内容</th><th>附件</th><th>得分 / 评语</th><th>操作</th></tr></thead><tbody>
          <tr v-for="row in roster.items" :key="row.student_id"><td><input v-if="row.submission" v-model="selectedStudentIds" type="checkbox" :value="row.student_id" :aria-label="`选择 ${row.student_name}`" /></td><td><strong>{{ row.student_name }}</strong><br /><small>{{ row.student_number }}</small></td><td class="answer-cell">{{ row.submission?.content || '尚未提交' }}<small v-if="row.submission"><br />{{ dateText(row.submission.submitted_at) }}</small></td><td><a v-if="row.submission?.attachment" :href="row.submission.attachment.download_url">{{ row.submission.attachment.name }}</a><span v-else>—</span></td><td><template v-if="row.submission"><input v-model="gradeDrafts[row.student_id].score" class="score-input" type="number" min="0" :max="selectedAssignment.max_score" step="0.01" placeholder="得分" /><textarea v-model="gradeDrafts[row.student_id].feedback" class="feedback-input" placeholder="评语" /></template><span v-else>—</span></td><td><button v-if="row.submission" class="button primary compact" :disabled="saving" @click="saveGrade(row.student_id)">保存批改</button></td></tr>
          <tr v-if="!roster.items.length"><td colspan="6" class="muted">班级中暂无学生。</td></tr>
        </tbody></table></div>
      </section>

      <section v-if="!isManager && selectedAssignment" class="card panel submit-panel">
        <div class="section-heading"><div><h2>{{ selectedAssignment.title }}</h2><p class="muted">{{ selectedAssignment.course_name }} · {{ selectedAssignment.learning_class_name }} · 截止 {{ dateText(selectedAssignment.due_at) }}</p></div><button class="button ghost" @click="selectedAssignment = null">返回</button></div>
        <p class="assignment-description">{{ selectedAssignment.description }}</p>
        <div v-if="selectedAssignment.my_submission?.status === 'graded'" class="result-box"><strong>得分：{{ selectedAssignment.my_submission.score }} / {{ selectedAssignment.max_score }}</strong><p>{{ selectedAssignment.my_submission.feedback || '教师未填写评语' }}</p></div>
        <form v-if="selectedAssignment.can_submit" class="form-field" @submit.prevent="submitHomework"><label>我的答案</label><textarea v-model="submissionContent" rows="8" placeholder="填写答案；也可以只上传附件。" /><label>附件（PDF、Word、TXT、PNG、JPG，最大 10 MB）</label><input type="file" accept=".pdf,.doc,.docx,.txt,.png,.jpg,.jpeg" @change="chooseSubmissionFile" /><a v-if="selectedAssignment.my_submission?.attachment" :href="selectedAssignment.my_submission.attachment.download_url">当前附件：{{ selectedAssignment.my_submission.attachment.name }}（{{ fileSize(selectedAssignment.my_submission.attachment.size) }}）</a><button class="button primary submit-button" :disabled="saving">{{ saving ? '提交中…' : selectedAssignment.my_submission ? '更新提交' : '提交作业' }}</button></form>
      </section>

      <section v-if="!selectedAssignment" class="card panel table-wrap">
        <p v-if="loading" class="muted">正在加载作业…</p>
        <table v-else class="data-table"><thead><tr><th>作业</th><th>课程 / 班级</th><th>截止时间</th><th>{{ isManager ? '提交进度' : '我的状态' }}</th><th>操作</th></tr></thead><tbody>
          <tr v-for="item in assignments" :key="item.id"><td><strong>{{ item.title }}</strong><br /><small>{{ item.knowledge_point_title || '未关联知识点' }}</small></td><td>{{ item.course_name }}<br /><small>{{ item.learning_class_name }}</small></td><td>{{ dateText(item.due_at) }}</td><td><template v-if="isManager"><span class="status" :class="{ off: item.status !== 'published' }">{{ item.status === 'draft' ? '草稿' : item.status === 'published' ? '已发布' : '已关闭' }}</span><br /><small>{{ item.submission_count }} 人提交 · {{ item.graded_count }} 人已批改</small></template><template v-else><span class="status" :class="{ off: !item.my_submission }">{{ item.my_submission?.status === 'graded' ? `已批改 ${item.my_submission.score} 分` : item.my_submission ? '已提交' : '未提交' }}</span></template></td><td><div class="actions"><template v-if="isManager"><button class="button ghost compact" @click="manageSubmissions(item)">提交与批改</button><button class="button ghost compact" @click="editAssignment(item)">编辑</button><button v-if="item.status !== 'closed'" class="button danger compact" @click="closeAssignment(item)">关闭</button></template><button v-else class="button primary compact" @click="openSubmission(item)">{{ item.can_submit ? (item.my_submission ? '修改提交' : '去完成') : '查看结果' }}</button></div></td></tr>
          <tr v-if="!assignments.length"><td colspan="5" class="muted">暂无可访问的作业。</td></tr>
        </tbody></table>
      </section>
    </div>
  </AppShell>
</template>

<style scoped>
.homework-main { width: 100%; }
.page-heading, .section-heading { display: flex; align-items: end; justify-content: space-between; gap: 20px; margin-bottom: 28px; }
.section-heading { align-items: start; margin-bottom: 18px; }
.section-heading h2 { margin: 0 0 6px; }
.section-heading p { margin: 0; }
.card { margin-bottom: 24px; }
.compact { padding: 7px 10px; font-size: 12px; }
small { color: #718697; }
.answer-cell { min-width: 220px; white-space: pre-wrap; }
.score-input, .feedback-input { display: block; width: 170px; border: 1px solid #bfd0db; border-radius: 8px; padding: 8px; font: inherit; }
.feedback-input { margin-top: 7px; min-height: 65px; resize: vertical; }
.batch-bar { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 16px; padding: 14px; border-radius: 12px; background: #f2f7fa; }
.batch-bar input { min-width: 150px; border: 1px solid #bfd0db; border-radius: 8px; padding: 8px 10px; font: inherit; }
.assignment-description { white-space: pre-wrap; line-height: 1.8; padding: 18px; background: #f6f9fb; border-radius: 12px; }
.result-box { margin: 18px 0; padding: 18px; border-radius: 12px; background: #e8f7ee; color: #176b42; }
.submit-panel form { max-width: 760px; margin-top: 22px; }
.submit-panel input, .submit-panel textarea { width: 100%; border: 1px solid #bfd0db; border-radius: 9px; padding: 10px 12px; font: inherit; }
.submit-button { width: fit-content; margin-top: 10px; }
@media (max-width: 680px) { .page-heading, .section-heading { align-items: stretch; flex-direction: column; } }
</style>
