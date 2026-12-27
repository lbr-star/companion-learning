<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import AppShell from '../components/AppShell.vue'
import { studentLocale } from '../i18n/studentLocale'
import CourseCatalogSelector from '../components/CourseCatalogSelector.vue'
import ProgrammingDatasetManager from '../components/ProgrammingDatasetManager.vue'
import ProgrammingPreview from '../components/ProgrammingPreview.vue'
import StudentCodeHistory from '../components/StudentCodeHistory.vue'
import StudentDatasetBar from '../components/StudentDatasetBar.vue'
import { confirmProgrammingWarnings, type AttemptDetail, type OutputRules, type ProgrammingDatasetItem } from '../api/practice'
import PythonCodeEditor from '../components/PythonCodeEditor.vue'
import { aiApi, type TutoringFollowUp, type WrongQuestionTutoring } from '../api/ai'
import { ApiError } from '../api/client'
import { learningApi, type Course } from '../api/learning'
import { practiceApi, type Attempt, type Practice, type PracticeCodeOutput, type PracticeDashboardRow, type PracticePayload, type ProgrammingTestCase, type Question, type QuestionPayload, type QuestionType } from '../api/practice'
import { useAuthStore } from '../stores/auth'

import { useCodeDrafts } from '../python/drafts'
import { usePythonPreview } from '../python/preview'
import { useJudge } from '../api/judge'

const { serverTrial, trialStatus, stopPreview, preview: runPreview } = usePythonPreview()
const { draftStatus, loadDraft, saveDraft, resetDraft } = useCodeDrafts('practice')
const { queueStatus, pending, submit: submitQueued } = useJudge<Attempt>()
const datasetCache = ref<Record<number, ProgrammingDatasetItem[]>>({})
const auth = useAuthStore()
const practices = ref<Practice[]>([])
const courses = ref<Course[]>([])
const questions = ref<Question[]>([])
const attempts = ref<Attempt[]>([])
const dashboardRows = ref<PracticeDashboardRow[]>([])
const selected = ref<Practice | null>(null)
const result = ref<Attempt | null>(null)
const tutoring = ref<WrongQuestionTutoring | null>(null)
const tutoringLoading = ref(false)
const tutoringError = ref('')
const followUps = ref<TutoringFollowUp[]>([])
const followUpQuestion = ref('')
const followUpLoading = ref(false)
const followUpError = ref('')
const exerciseAnswers = reactive<Record<number, string>>({})
const revealedExercises = ref<number[]>([])
const answers = reactive<Record<string, string | string[]>>({})
const codeInputs = ref<Record<number, string>>({})
const codeOutputs = ref<Record<number, PracticeCodeOutput>>({})
const runningQuestion = ref<number | null>(null)
const loading = ref(true)
const saving = ref(false)
const exporting = ref(false)
const message = ref('')
const errorMessage = ref('')
const showPracticeForm = ref(false)
const showQuestionPanel = ref(false)
const showStats = ref(false)
const editingPracticeId = ref<number | null>(null)
const editingQuestionId = ref<number | null>(null)
const form = reactive({
  course: 0, learning_class: 0, knowledge_point: 0, title: '', instructions: '',
  pass_score: '60.00', max_attempts: 0, due_at: '', status: 'draft' as PracticePayload['status'],
})
const preview = ref<InstanceType<typeof ProgrammingPreview>>()
const outputRules = ref<OutputRules>({})
const useStarterCode = ref(false)
const questionForm = reactive({
  question_type: 'single_choice' as QuestionPayload['question_type'], prompt: '',
  options_text: '', correct_answer: '', correct_answers_text: '', case_sensitive: false, strict_code: false,
  test_cases: [] as ProgrammingTestCase[], starter_code: '', explanation: '', points: '10.00', order: 0,
})
const isManager = computed(() => auth.user?.role === 'admin' || auth.user?.role === 'teacher')
const wrongDetails = computed(() => result.value?.result_details.filter((item) => !item.correct) ?? [])
const selectedCourse = computed(() => courses.value.find((item) => item.id === form.course) ?? null)
const totalPoints = computed(() => questions.value.reduce(
  (total, question) => total + Number(question.points), 0,
))
const choiceOptions = computed(() => questionForm.options_text.split('\n').map((item) => item.trim()).filter(Boolean))
const questionLocked = computed(() => Boolean(
  selected.value && (selected.value.status === 'closed' || selected.value.attempt_count > 0),
))
const unansweredCount = computed(() => questions.value.filter((question) => {
  const answer = answers[String(question.id)]
  return Array.isArray(answer) ? answer.length === 0 : !String(answer ?? '').trim()
}).length)
function errorText(error: unknown) {
  if (!(error instanceof ApiError)) return '操作失败，请稍后重试'
  const detail = Object.values(error.details)[0]
  return Array.isArray(detail) ? String(detail[0]) : error.message
}
function dateText(value: string | null) { return value ? new Date(value).toLocaleString(studentLocale.value, { hour12: false }) : '不限时' }
function toLocalInput(value: string | null) {
  if (!value) return ''
  const date = new Date(value)
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16)
}

async function load() {
  loading.value = true
  try {
    practices.value = (await practiceApi.practices()).items
    if (isManager.value) courses.value = (await learningApi.courses()).items
  } catch (error) { errorMessage.value = errorText(error) }
  finally { loading.value = false }
}
function courseChanged() {
  form.learning_class = selectedCourse.value?.classes[0]?.id ?? 0
  form.knowledge_point = 0
}
async function newPractice() {
  editingPracticeId.value = null
  const course = courses.value[0]
  Object.assign(form, { course: course?.id ?? 0, learning_class: course?.classes[0]?.id ?? 0, knowledge_point: 0, title: '', instructions: '', pass_score: '60.00', max_attempts: 0, due_at: '', status: 'draft' })
  showPracticeForm.value = true; showQuestionPanel.value = false; showStats.value = false; selected.value = null
}
async function editPractice(item: Practice) {
  editingPracticeId.value = item.id
  Object.assign(form, { course: item.course_id, learning_class: item.learning_class_id, knowledge_point: item.knowledge_point_id ?? 0, title: item.title, instructions: item.instructions, pass_score: item.pass_score, max_attempts: 0, due_at: toLocalInput(item.due_at), status: item.status })
  showPracticeForm.value = true; showQuestionPanel.value = false; showStats.value = false; selected.value = null
}
async function savePractice() {
  saving.value = true; errorMessage.value = ''
  try {
    if (editingPracticeId.value && form.status === 'published'
      && !await confirmProgrammingWarnings('practices', editingPracticeId.value)) return
    const payload: PracticePayload = { course: form.course, learning_class: form.learning_class, knowledge_point: form.knowledge_point || null, title: form.title.trim(), instructions: form.instructions.trim(), pass_score: form.pass_score, max_attempts: 0, due_at: form.due_at ? new Date(form.due_at).toISOString() : null, status: form.status }
    const saved = editingPracticeId.value
      ? await practiceApi.update(editingPracticeId.value, payload)
      : await practiceApi.create({ ...payload, status: 'draft' })
    message.value = editingPracticeId.value ? '练习已更新' : '练习草稿已创建，请继续配置题目'
    showPracticeForm.value = false
    await load()
    if (!editingPracticeId.value) {
      const refreshed = practices.value.find((item) => item.id === saved.id) ?? saved
      await manageQuestions(refreshed)
    }
  } catch (error) { errorMessage.value = errorText(error) }
  finally { saving.value = false }
}
async function closePractice(item: Practice) {
  if (!window.confirm(`确定关闭练习“${item.title}”吗？`)) return
  try { await practiceApi.close(item.id); message.value = '练习已关闭'; await load() }
  catch (error) { errorMessage.value = errorText(error) }
}

function resetQuestion() {
  editingQuestionId.value = null
  outputRules.value = {}
  useStarterCode.value = false
  Object.assign(questionForm, { question_type: 'single_choice', prompt: '', options_text: '', correct_answer: '', correct_answers_text: '', case_sensitive: false, strict_code: false, test_cases: [], starter_code: '', explanation: '', points: '10.00', order: questions.value.length + 1 })
}
async function manageQuestions(item: Practice) {
  selected.value = item; showPracticeForm.value = false; showQuestionPanel.value = true; showStats.value = false
  try { questions.value = await practiceApi.questions(item.id); resetQuestion() }
  catch (error) { errorMessage.value = errorText(error) }
}
async function refreshQuestions() {
  if (!selected.value) return
  try { questions.value = await practiceApi.questions(selected.value.id) }
  catch { /* ignore refresh error */ }
}
async function publishPractice() {
  if (!selected.value || !questions.value.length) return
  if (!window.confirm(`确认发布练习“${selected.value.title}”吗？发布后学生即可开始作答。`)) return
  saving.value = true; errorMessage.value = ''
  try {
    if (!await confirmProgrammingWarnings('practices', selected.value.id)) return
    const updated = await practiceApi.update(selected.value.id, { status: 'published' })
    message.value = '练习已发布，学生现在可以开始作答'
    await load()
    selected.value = practices.value.find((item) => item.id === updated.id) ?? updated
  } catch (error) { errorMessage.value = errorText(error) }
  finally { saving.value = false }
}
function editQuestion(item: Question) {
  editingQuestionId.value = item.id
  outputRules.value = item.question_type === 'programming' ? { ...item.answer_config } : {}
  useStarterCode.value = Boolean(item.starter_code?.trim())
  Object.assign(questionForm, { question_type: item.question_type, prompt: item.prompt, options_text: ['single_choice', 'multiple_choice'].includes(item.question_type) ? item.options.join('\n') : '', correct_answer: item.correct_answer ?? '', correct_answers_text: item.answer_config?.accepted_answers?.join('\n') ?? '', case_sensitive: item.answer_config?.case_sensitive ?? false, strict_code: item.answer_config?.strict_code ?? false, test_cases: (item.test_cases ?? []).map((test) => ({ ...test })), starter_code: item.starter_code ?? '', explanation: item.explanation ?? '', points: item.points, order: item.order })
}
function addTestCase() { if (questionForm.test_cases.length < 20) questionForm.test_cases.push({ input: '', expected_output: '', is_hidden: false }) }
function removeTestCase(index: number) { questionForm.test_cases.splice(index, 1) }
function questionTypeText(type: QuestionType) {
  return ({ single_choice: '单选题', multiple_choice: '多选题', true_false: '判断题', fill_blank: '填空题', short_answer: '简答题', programming: '编程题' })[type]
}
function displayAnswer(value: string | string[]) { return Array.isArray(value) ? value.join('、') : value || '未作答' }
function configuredAnswerText(item: Question) {
  if (item.question_type === 'programming') {
    const cases = item.test_cases ?? []
    if (!cases.length) return '开放运行校验（无报错且有非空输出）'
    const openCount = cases.filter((c) => !c.expected_output.trim()).length
    return openCount ? `${cases.length} 个用例（含 ${openCount} 个非空输出校验）` : `${cases.length} 个测试用例`
  }
  if (item.answer_config?.strict_code) return '代码答案（严格匹配格式）'
  if (['multiple_choice', 'fill_blank', 'short_answer'].includes(item.question_type)) {
    return item.answer_config?.accepted_answers?.join('、') || '未配置'
  }
  return item.correct_answer || '未配置'
}
async function saveQuestion() {
  if (questionForm.question_type === 'programming' && preview.value && !preview.value.confirmSave()) return
  if (!selected.value) return
  saving.value = true
  const textAnswerType = ['fill_blank', 'short_answer'].includes(questionForm.question_type)
  const acceptedAnswers = textAnswerType && questionForm.strict_code
    ? [questionForm.correct_answers_text]
    : questionForm.correct_answers_text.split('\n').map((item) => item.trim()).filter(Boolean)
  const isChoice = ['single_choice', 'multiple_choice'].includes(questionForm.question_type)
  const payload: QuestionPayload = { question_type: questionForm.question_type, prompt: questionForm.prompt.trim(), options: isChoice ? questionForm.options_text.split('\n').map((item) => item.trim()).filter(Boolean) : [], correct_answer: questionForm.correct_answer.trim(), answer_config: questionForm.question_type === 'programming' ? outputRules.value : ['multiple_choice', 'fill_blank', 'short_answer'].includes(questionForm.question_type) ? { accepted_answers: acceptedAnswers, case_sensitive: questionForm.strict_code ? true : questionForm.case_sensitive, strict_code: textAnswerType && questionForm.strict_code } : {}, test_cases: questionForm.question_type === 'programming' ? questionForm.test_cases.map((test) => ({ ...test })) : [], programming_language: questionForm.question_type === 'programming' ? 'python' : '', starter_code: questionForm.question_type === 'programming' && useStarterCode.value ? questionForm.starter_code : '', explanation: questionForm.explanation.trim(), points: questionForm.points, order: questionForm.order }
  if (payload.question_type === 'programming' && preview.value) payload.answer_config = preview.value.rulesToSave()
  try {
    if (editingQuestionId.value) await practiceApi.updateQuestion(selected.value.id, editingQuestionId.value, payload)
    else await practiceApi.createQuestion(selected.value.id, payload)
    message.value = editingQuestionId.value ? '题目已更新' : '题目已添加'
    questions.value = await practiceApi.questions(selected.value.id); resetQuestion(); await load()
  } catch (error) { errorMessage.value = errorText(error) }
  finally { saving.value = false }
}
async function deleteQuestion(item: Question) {
  if (!selected.value || !window.confirm('确定删除这道题吗？')) return
  try { await practiceApi.deleteQuestion(selected.value.id, item.id); questions.value = await practiceApi.questions(selected.value.id); message.value = '题目已删除'; resetQuestion(); await load() }
  catch (error) { errorMessage.value = errorText(error) }
}
async function showAttemptStats(item: Practice) {
  selected.value = item; showStats.value = true; showQuestionPanel.value = false; showPracticeForm.value = false
  try {
    const [attemptItems, dashboard] = await Promise.all([practiceApi.attempts(item.id), practiceApi.dashboard(item.id)])
    attempts.value = attemptItems; dashboardRows.value = dashboard.rows
  }
  catch (error) { errorMessage.value = errorText(error) }
}
async function exportClass(item: Practice) {
  exporting.value = true; errorMessage.value = ''
  try { await practiceApi.exportClass(item.course_id, item.learning_class_id); message.value = '班级学习数据已导出' }
  catch (error) { errorMessage.value = errorText(error) }
  finally { exporting.value = false }
}

function initAnswers() {
  codeInputs.value = {}
  codeOutputs.value = {}
  datasetCache.value = {}
  runningQuestion.value = null
  Object.keys(answers).forEach((key) => delete answers[key])
  for (const question of questions.value) {
    answers[String(question.id)] = question.question_type === 'multiple_choice'
      ? []
      : question.question_type === 'programming'
        ? loadDraft(question.id, question.starter_code ?? '')
        : ''
  }
}
function stringAnswer(questionId: number) {
  const value = answers[String(questionId)]
  return typeof value === 'string' ? value : ''
}
function setStringAnswer(questionId: number, value: string) {
  delete codeOutputs.value[questionId]
  answers[String(questionId)] = value
  const q = questions.value.find((item) => item.id === questionId)
  if (q?.question_type === 'programming') saveDraft(questionId, value)
}
function submittedError(detail: AttemptDetail) {
  return detail.test_results?.find(item => !item.hidden && item.error)
}
function resetStarterCode(question: Question) {
  const starter = question.starter_code ?? ''
  if (stringAnswer(question.id) !== starter && !window.confirm('确定放弃当前修改并恢复为老师提供的初始代码模板吗？')) return
  delete codeOutputs.value[question.id]
  answers[String(question.id)] = resetDraft(question.id, starter)
}
async function loadStudentDatasets(questionId: number, includeContent = false) {
  if (!selected.value) return []
  const cached = datasetCache.value[questionId]
  if (cached && (!includeContent || cached.every((item) => typeof item.content === 'string'))) return cached
  const res = await practiceApi.datasets(selected.value.id, questionId, includeContent)
  datasetCache.value[questionId] = res.items
  return res.items
}
async function runCode(questionId: number) {
  const source = answers[String(questionId)]
  if (!selected.value || saving.value || runningQuestion.value !== null
      || typeof source !== 'string' || !source.trim()) return
  const practiceId = selected.value.id
  const outputs = codeOutputs.value
  runningQuestion.value = questionId
  delete outputs[questionId]
  errorMessage.value = ''
  try {
    const stdin = codeInputs.value[questionId] ?? ''
    const q = questions.value.find((item) => item.id === questionId)
    let datasets: { filename: string; content: string }[] | undefined
    if (!serverTrial.value && q?.datasets?.length) {
      const loaded = await loadStudentDatasets(questionId, true)
      datasets = loaded.map((item) => ({ filename: item.filename, content: item.content ?? '' }))
    }
    outputs[questionId] = await runPreview(
      source, stdin, () => practiceApi.runCode(practiceId, questionId, source, stdin), datasets,
    )
  } catch (error) {
    if (selected.value?.id === practiceId && outputs === codeOutputs.value) errorMessage.value = errorText(error)
  } finally { runningQuestion.value = null }
}
function hasPendingGrade(id: number) {
  return Boolean(pending('/practices/' + id + '/submit/'))
}
async function startPractice(item: Practice) {
  questions.value = []
  selected.value = item; result.value = item.my_latest_attempt; tutoring.value = null; tutoringError.value = ''; followUps.value = []; followUpQuestion.value = ''; followUpError.value = ''; initAnswers()
  try {
    const [questionItems, attemptItems] = await Promise.all([
      practiceApi.questions(item.id), practiceApi.attempts(item.id),
    ])
    questions.value = questionItems
    attempts.value = attemptItems
    initAnswers()
    if (hasPendingGrade(item.id)) {
      result.value = null
      await submitPractice()
      return
    }
    if (result.value && wrongDetails.value.length) void loadTutoring(result.value)
  }
  catch (error) { errorMessage.value = errorText(error) }
}
function viewAttempt(attempt: Attempt) {
  result.value = attempt
  tutoring.value = null
  tutoringError.value = ''
  followUps.value = []
  followUpQuestion.value = ''
  followUpError.value = ''
  if (wrongDetails.value.length) void loadTutoring(attempt)
}
async function loadTutoring(attempt: Attempt) {
  tutoringLoading.value = true; tutoringError.value = ''; tutoring.value = null
  followUps.value = []; followUpQuestion.value = ''; followUpError.value = ''
  Object.keys(exerciseAnswers).forEach((key) => delete exerciseAnswers[Number(key)])
  revealedExercises.value = []
  try {
    const record = await aiApi.wrongQuestionTutoring(attempt.id)
    if (result.value?.id !== attempt.id) return
    tutoring.value = record
    followUps.value = (await aiApi.tutoringFollowUps(record.id)).items
  }
  catch (error) { tutoringError.value = errorText(error) }
  finally { tutoringLoading.value = false }
}
async function askFollowUp() {
  const text = followUpQuestion.value.trim()
  if (!tutoring.value || !text || followUpLoading.value) return
  followUpLoading.value = true; followUpError.value = ''
  try {
    const response = await aiApi.askTutoringFollowUp(tutoring.value.id, text)
    followUps.value.push(response)
    followUpQuestion.value = ''
  } catch (error) { followUpError.value = errorText(error) }
  finally { followUpLoading.value = false }
}
function revealExercise(index: number) {
  if (!revealedExercises.value.includes(index)) revealedExercises.value.push(index)
}
function retryPractice() {
  result.value = null; tutoring.value = null; tutoringError.value = ''; followUps.value = []; followUpQuestion.value = ''; followUpError.value = ''
  initAnswers()
}
async function submitPractice() {
  if (!selected.value || saving.value || runningQuestion.value !== null || !questions.value.length) return
  const practiceId = selected.value.id
  const path = '/practices/' + practiceId + '/submit/'
  if (!pending(path) && unansweredCount.value && !window.confirm(`还有 ${unansweredCount.value} 道题未作答，确认提交吗？`)) return
  saving.value = true
  errorMessage.value = ''
  try {
    result.value = questions.value.some(q => q.question_type === 'programming') || pending(path)
      ? await submitQueued(path, answers)
      : await practiceApi.submit(practiceId, { ...answers })
    attempts.value = [result.value, ...attempts.value.filter(item => item.id !== result.value?.id)]
    message.value = result.value.passed ? '练习已通过！' : '本次练习未通过，正在生成 AI 错题辅导'
    if (wrongDetails.value.length) void loadTutoring(result.value)
    await load()
    selected.value = practices.value.find(item => item.id === practiceId) ?? selected.value
  }
  catch (error) { errorMessage.value = errorText(error) }
  finally { saving.value = false }
}
onMounted(load)
</script>

<template>
  <AppShell :title="isManager ? '练习管理' : '我的练习'" :subtitle="isManager ? '配置多种题型、自动判分并查看全班练习情况' : '完成正式练习、查看答案解析与错题辅导'">
    <div class="practice-main">
      <header class="page-heading"><div><p class="eyebrow">确定性自动判分</p><h1 class="page-title">{{ isManager ? '练习管理' : '我的练习' }}</h1><p class="muted">{{ isManager ? '正式练习与闯关游戏已分开，练习成绩单独统计。' : '完成正式练习、查看答案解析与错题辅导。' }}</p></div><button v-if="isManager" class="button primary" @click="newPractice">新建练习</button></header>
      <p v-if="message" class="success">{{ message }}</p><p v-if="errorMessage" class="notice">{{ errorMessage }}</p>

      <form v-if="isManager && showPracticeForm" class="card panel form-grid" @submit.prevent="savePractice">
        <div class="form-field"><label>课程</label><select v-model.number="form.course" required @change="courseChanged"><option :value="0" disabled>请选择</option><option v-for="course in courses" :key="course.id" :value="course.id">{{ course.name }}</option></select></div>
        <div class="form-field"><label>班级</label><select v-model.number="form.learning_class" required><option :value="0" disabled>请选择</option><option v-for="item in selectedCourse?.classes ?? []" :key="item.id" :value="item.id">{{ item.name }}</option></select></div>
        <CourseCatalogSelector v-model="form.knowledge_point" :course-id="form.course" :required="Boolean(editingPracticeId && form.status === 'published')" />
        <div class="form-field"><label>状态</label><select v-model="form.status"><option value="draft">保存草稿</option><option v-if="editingPracticeId && form.status === 'published'" value="published">已发布</option><option v-if="editingPracticeId && form.status === 'closed'" value="closed">已关闭</option></select><small>新练习先保存草稿、配置题目，再从题目页面发布。</small></div>
        <div class="form-field full"><label>练习标题</label><input v-model="form.title" required /></div><div class="form-field full"><label>练习说明</label><textarea v-model="form.instructions" /></div>
        <div class="form-field"><label>及格百分比</label><input v-model="form.pass_score" type="number" min="0" max="100" step="0.01" required /></div><div class="form-field"><label>作答次数</label><input value="不限次数" disabled /></div><div class="form-field"><label>截止时间</label><input v-model="form.due_at" type="datetime-local" /></div>
        <div class="actions form-field full"><button class="button primary" :disabled="saving">保存练习</button><button type="button" class="button ghost" @click="showPracticeForm = false">取消</button></div>
      </form>

      <section v-if="isManager && showQuestionPanel && selected" class="card readiness-panel">
        <div><p class="eyebrow">发布检查</p><h2>{{ selected.title }}</h2><p>{{ selected.catalog_path?.display_name || '尚未关联三级知识点' }}</p></div>
        <div class="readiness-metrics"><span :class="{ ready: selected.catalog_path }">{{ selected.catalog_path ? '✓' : '!' }} 三级知识点</span><span :class="{ ready: questions.length }">{{ questions.length ? '✓' : '!' }} {{ questions.length }} 道题</span><span :class="{ ready: totalPoints > 0 }">{{ totalPoints > 0 ? '✓' : '!' }} 总分 {{ totalPoints }}</span></div>
        <div class="actions"><button v-if="selected.status === 'draft'" class="button primary" :disabled="saving || !selected.catalog_path || !questions.length" @click="publishPractice">发布练习</button><span v-else class="status" :class="{ off: selected.status !== 'published' }">{{ selected.status === 'published' ? '已发布' : '已关闭' }}</span><button class="button ghost" @click="showQuestionPanel = false; selected = null">返回列表</button></div>
      </section>

      <section v-if="isManager && showQuestionPanel && selected" class="question-layout">
        <form v-if="!questionLocked" class="card panel form-grid" @submit.prevent="saveQuestion">
          <div class="form-field full"><h2>{{ selected.title }} · 题目配置</h2></div>
          <div class="form-field"><label>题型</label><select v-model="questionForm.question_type"><option value="single_choice">单选题</option><option value="multiple_choice">多选题</option><option value="true_false">判断题</option><option value="fill_blank">填空题</option><option value="short_answer">简答题</option><option value="programming">Python 编程题（按输出判分）</option></select></div>
          <div class="form-field"><label>分值</label><input v-model="questionForm.points" type="number" min="0.01" step="0.01" required /></div>
          <div class="form-field full"><label>题目</label><textarea v-model="questionForm.prompt" required /></div>
          <div v-if="['single_choice', 'multiple_choice'].includes(questionForm.question_type)" class="form-field full"><label>选项（每行一个）</label><textarea v-model="questionForm.options_text" required /></div>
          <div v-if="questionForm.question_type === 'true_false'" class="form-field"><label>正确答案</label><select v-model="questionForm.correct_answer" required><option value="正确">正确</option><option value="错误">错误</option></select></div>
          <div v-else-if="questionForm.question_type === 'single_choice'" class="form-field"><label>正确答案</label><select v-model="questionForm.correct_answer" required><option value="" disabled>请选择正确选项</option><option v-for="option in choiceOptions" :key="option" :value="option">{{ option }}</option></select></div>
          <div v-else-if="['multiple_choice', 'fill_blank', 'short_answer'].includes(questionForm.question_type)" class="form-field full"><label>{{ questionForm.question_type === 'multiple_choice' ? '正确选项（每行一个）' : questionForm.strict_code ? '标准代码片段（完整填写，保留缩进和换行）' : '可接受答案（每行一个）' }}</label><PythonCodeEditor v-if="questionForm.question_type !== 'multiple_choice' && questionForm.strict_code" v-model="questionForm.correct_answers_text" min-height="160px" placeholder="请输入标准 Python 代码片段" aria-label="标准代码片段" /><textarea v-else v-model="questionForm.correct_answers_text" required spellcheck="false" /><template v-if="questionForm.question_type !== 'multiple_choice'"><label class="inline-check"><input v-model="questionForm.strict_code" type="checkbox" /> 代码片段格式（适合补全代码，按文本严格匹配）</label><small class="muted">需要学生提交完整程序时，请选择“Python 编程题”，系统只按测试用例输出判分。</small><label v-if="!questionForm.strict_code" class="inline-check"><input v-model="questionForm.case_sensitive" type="checkbox" /> 区分英文大小写</label></template></div>
          <div v-if="questionForm.question_type === 'programming'" class="form-field full"><label class="inline-check"><input v-model="useStarterCode" type="checkbox" @change="!useStarterCode && (questionForm.starter_code = '')" /> 为学生预置起始代码框架（⚠️ 学生答题时直接可见，请勿填写标准答案）</label><template v-if="useStarterCode"><p class="starter-danger">⚠️ 注意：此处代码会原样显示在学生代码框里！仅用于提供 import 或 TODO 挖空骨架；验证标答请用下方「教师试运行」，交卷后展示参考代码请填「答案解析」。</p><PythonCodeEditor v-model="questionForm.starter_code" min-height="150px" placeholder="# 仅填写学生可见的起始骨架，切勿写入完整答案&#10;import jieba&#10;&#10;def solve(text):&#10;    # TODO: 请在此补全你的代码&#10;    pass" aria-label="学生初始代码框架" /></template><small v-else class="muted">默认不预置代码，学生从空白编辑器开始编写。</small></div>
          <div v-if="questionForm.question_type === 'programming'" class="form-field full test-editor"><div class="test-heading"><label>测试用例（可选，不填则仅校验运行无报错且有非空输出）</label><button type="button" class="button ghost compact" :disabled="questionForm.test_cases.length >= 20" @click="addTestCase">添加用例</button></div><article v-for="(test, index) in questionForm.test_cases" :key="index" class="test-case"><strong>用例 {{ index + 1 }}</strong><textarea v-model="test.input" placeholder="标准输入（可选）" /><textarea v-model="test.expected_output" placeholder="期望输出（可选，留空仅校验无报错且有非空输出）" /><label class="inline-check"><input v-model="test.is_hidden" type="checkbox" /> 隐藏用例</label><button type="button" class="button danger compact" @click="removeTestCase(index)">移除</button></article><p v-if="!questionForm.test_cases.length || questionForm.test_cases.some((t) => !t.expected_output.trim())" class="answer-warning">当前未配置期望输出：提交时将仅校验代码运行无报错且产生非空输出，不会核对输出内容正确性。</p><p v-else class="muted">学生可以使用任意正确写法；代码从标准输入读取，系统按期望输出核对结果。</p></div>
          <ProgrammingDatasetManager v-if="questionForm.question_type === 'programming'" owner-type="practice"
            :practice-id="selected.id" :question-id="editingQuestionId" :disabled="saving || questionLocked"
            @changed="refreshQuestions" />
          <ProgrammingPreview v-if="questionForm.question_type === 'programming'" ref="preview"
            :key="editingQuestionId ?? 'new'" v-model="outputRules" :cases="questionForm.test_cases" :existing="!!editingQuestionId"
            owner-type="practice" :question-id="editingQuestionId" :disabled="saving || questionLocked" />
          <div class="form-field"><label>排序</label><input v-model.number="questionForm.order" type="number" min="0" /></div>
          <div class="form-field full"><label>答案解析</label><textarea v-model="questionForm.explanation" /></div>
          <div class="actions form-field full"><button class="button primary" :disabled="saving">{{ editingQuestionId ? '保存修改' : '添加题目' }}</button><button v-if="editingQuestionId" type="button" class="button ghost" @click="resetQuestion">取消编辑</button><button type="button" class="button ghost" @click="showQuestionPanel = false; selected = null">返回列表</button></div>
        </form>
        <section v-else class="card panel locked-panel"><h2>题目已锁定</h2><p>练习已关闭或已经产生学生作答。为保证历史成绩可追溯，不能继续新增、修改或删除题目。</p></section>
        <section class="card panel"><h2>已有题目</h2><ol class="question-list"><li v-for="item in questions" :key="item.id"><strong>{{ item.prompt }}</strong><small>{{ questionTypeText(item.question_type) }} · {{ item.points }} 分<template v-if="item.datasets?.length"> · {{ item.datasets.length }} 个数据集</template> · 答案：{{ configuredAnswerText(item) }}</small><div v-if="!questionLocked" class="actions"><button class="button ghost compact" @click="editQuestion(item)">编辑</button><button class="button danger compact" @click="deleteQuestion(item)">删除</button></div></li><li v-if="!questions.length" class="muted">暂无题目，请先添加题目后再发布练习。</li></ol></section>
      </section>

      <section v-if="isManager && showStats && selected" class="card panel"><div class="section-heading"><div><h2>{{ selected.title }} · 全班练习情况</h2><p class="muted">全班 {{ dashboardRows.length }} 人，{{ selected.participant_count }} 人已参与，共 {{ selected.attempt_count }} 次作答</p></div><div class="actions"><button class="button primary" :disabled="exporting" @click="exportClass(selected)">{{ exporting ? '导出中…' : '导出全班数据' }}</button><button class="button ghost" @click="showStats = false; selected = null">返回列表</button></div></div><h3>学生完成概览</h3><div class="table-wrap"><table class="data-table"><thead><tr><th>学生</th><th>尝试次数</th><th>最佳成绩</th><th>状态</th></tr></thead><tbody><tr v-for="row in dashboardRows" :key="row.student_id"><td>{{ row.student_name }}<br /><small>{{ row.student_number }}</small></td><td>{{ row.attempt_count }}</td><td>{{ row.best_percentage ? `${row.best_percentage}%` : '—' }}</td><td><span class="status" :class="{ off: !row.passed }">{{ row.status }}</span></td></tr></tbody></table></div><h3 class="history-title">历次作答明细</h3><div class="table-wrap"><table class="data-table"><thead><tr><th>学生</th><th>次数</th><th>得分</th><th>百分比</th><th>结果</th><th>时间</th></tr></thead><tbody><tr v-for="attempt in attempts" :key="attempt.id"><td>{{ attempt.student_name }}<br /><small>{{ attempt.student_number }}</small></td><td>第 {{ attempt.attempt_number }} 次</td><td>{{ attempt.score }} / {{ attempt.total_score }}</td><td>{{ attempt.percentage }}%</td><td><span class="status" :class="{ off: !attempt.passed }">{{ attempt.passed ? '通过' : '未通过' }}</span></td><td>{{ dateText(attempt.submitted_at) }}</td></tr><tr v-if="!attempts.length"><td colspan="6" class="muted">暂无作答记录。</td></tr></tbody></table></div></section>

      <section v-if="!isManager && selected" class="card panel answer-panel">
        <div class="section-heading"><div><h2>{{ selected.title }}</h2><p class="muted">{{ selected.catalog_path?.display_name || selected.knowledge_point_title }}</p><p class="muted">及格 {{ selected.pass_score }}% · 作答次数不限 · 截止 {{ dateText(selected.due_at) }}</p></div><button class="button ghost" :disabled="saving || runningQuestion !== null" @click="selected = null; result = null; tutoring = null">返回列表</button></div>
        <p>{{ selected.instructions }}</p>
        <form v-if="!result" @submit.prevent="submitPractice">
          <article v-for="(question, index) in questions" :key="question.id" class="answer-question" :inert="saving">
            <h3>{{ index + 1 }}. {{ question.prompt }} <small>（{{ questionTypeText(question.question_type) }} · {{ question.points }} 分）</small></h3>
            <template v-if="question.question_type === 'multiple_choice'"><label v-for="option in question.options" :key="option" class="option"><input v-model="answers[String(question.id)]" type="checkbox" :value="option" />{{ option }}</label></template>
            <template v-else-if="['single_choice', 'true_false'].includes(question.question_type)"><label v-for="option in question.options" :key="option" class="option"><input v-model="answers[String(question.id)]" type="radio" :name="`question-${question.id}`" :value="option" />{{ option }}</label></template>
            <PythonCodeEditor v-else-if="question.question_type === 'fill_blank' && question.answer_format === 'code'" :model-value="stringAnswer(question.id)" min-height="150px" placeholder="请按标准代码格式填写，空格、缩进和换行均参与判分" :aria-label="`第 ${index + 1} 题代码作答`" @update:model-value="setStringAnswer(question.id, $event)" />
            <input v-else-if="question.question_type === 'fill_blank'" v-model="answers[String(question.id)]" class="text-answer" placeholder="填写答案" />
            <PythonCodeEditor v-else-if="question.question_type === 'short_answer' && question.answer_format === 'code'" :model-value="stringAnswer(question.id)" min-height="200px" placeholder="请按标准代码格式填写，空格、缩进和换行均参与判分" :aria-label="`第 ${index + 1} 题代码作答`" @update:model-value="setStringAnswer(question.id, $event)" />
            <textarea v-else-if="question.question_type === 'short_answer'" v-model="answers[String(question.id)]" class="text-answer" rows="4" placeholder="填写简答内容" spellcheck="false" />
            <div v-else class="code-workspace">
              <StudentDatasetBar :datasets="question.datasets ?? []"
                :load-details="() => loadStudentDatasets(question.id)" />
              <div class="code-toolbar">
                <label class="code-note">试运行环境
                  <select v-model="serverTrial" :disabled="saving || runningQuestion !== null" @change="codeOutputs = {}">
                    <option :value="false">浏览器 · Python / NumPy / Pandas</option>
                    <option :value="true">服务器 · 分词 / NLTK / PyTorch</option>
                  </select>
                </label>
                <div class="actions">
                  <small v-if="draftStatus[question.id]" class="draft-note">{{ draftStatus[question.id] }}</small>
                  <button v-if="question.starter_code" type="button" class="button ghost compact" :disabled="saving || runningQuestion === question.id" @click="resetStarterCode(question)">恢复初始模板</button>
                </div>
              </div>
              <StudentCodeHistory :question-id="question.id" :attempts="attempts"
                :disabled="saving || runningQuestion === question.id"
                @load-code="setStringAnswer(question.id, $event)" />
              <PythonCodeEditor :model-value="stringAnswer(question.id)" min-height="240px" :error-line="codeOutputs[question.id]?.error_line" :error-text="codeOutputs[question.id]?.stderr" :disabled="saving || runningQuestion === question.id" placeholder="# 在此编写 Python 代码，按 Ctrl+Enter 可快速试运行&#10;text = input().strip()&#10;print(text)" :aria-label="`第 ${index + 1} 题 Python 代码`" @update:model-value="setStringAnswer(question.id, $event)" @run="runCode(question.id)" />
              <label :for="`practice-input-${question.id}`" class="code-input-label">试运行输入（可选）</label>
              <textarea :id="`practice-input-${question.id}`" v-model="codeInputs[question.id]" @input="delete codeOutputs[question.id]" class="text-answer code-input" rows="2" maxlength="10000" :disabled="saving || runningQuestion === question.id" placeholder="模拟标准输入（input() 读取的内容），留空表示无输入" spellcheck="false" />
              <div class="actions">
                <button type="button" class="button ghost" :disabled="saving || runningQuestion !== null || !selected.can_attempt || !stringAnswer(question.id).trim()" @click="runCode(question.id)">{{ runningQuestion === question.id ? '运行中…' : '运行代码 (Ctrl+Enter)' }}</button>
                <button v-if="runningQuestion === question.id && !serverTrial" type="button" class="button ghost compact" @click="stopPreview">停止</button>
                <small role="status">{{ runningQuestion === question.id ? trialStatus : '试运行不计分，正式提交以服务器结果为准。' }}</small>
              </div>
              <div v-if="codeOutputs[question.id]" class="code-output" aria-live="polite">
                <strong>运行输出</strong>
                <pre>{{ codeOutputs[question.id]?.stdout || '无输出' }}</pre>
              </div>
            </div>
          </article>
          <p v-if="unansweredCount" class="answer-warning">还有 {{ unansweredCount }} 道题未作答，提交前请检查。</p>
          <button class="button primary" aria-live="polite" :disabled="saving || runningQuestion !== null || !selected.can_attempt || !questions.length">{{ queueStatus || (saving ? '判分中…' : '提交并判分') }}</button>
        </form>
        <section v-else class="result-panel">
          <div class="score-summary" :class="{ failed: !result.passed }"><strong>{{ result.percentage }}%</strong><span>{{ result.passed ? '练习通过' : '本次未通过' }} · {{ result.score }}/{{ result.total_score }} 分</span></div>
          <nav v-if="attempts.length" class="attempt-history" aria-label="历次作答"><span>历次作答</span><button v-for="attempt in attempts" :key="attempt.id" type="button" :class="{ active: attempt.id === result.id }" @click="viewAttempt(attempt)">第 {{ attempt.attempt_number }} 次 · {{ attempt.percentage }}%</button></nav>
          <ol class="result-list"><li v-for="detail in result.result_details" :key="detail.question_id"><strong :class="detail.correct ? 'correct' : 'wrong'">{{ detail.correct ? '正确' : '未完全通过' }} · {{ detail.prompt }}</strong><p v-if="detail.question_type !== 'programming'">你的答案：{{ displayAnswer(detail.answer) }}；参考答案：{{ displayAnswer(detail.correct_answer) }}</p><p v-else>测试通过 {{ detail.passed_tests ?? 0 }}/{{ detail.total_tests ?? 0 }}，本题得分 {{ detail.awarded }}/{{ detail.points }}</p>
            <PythonCodeEditor v-if="detail.question_type === 'programming' && typeof detail.answer === 'string' && submittedError(detail)"
              :key="result.id" :model-value="detail.answer" disabled aria-label="提交时的代码" min-height="130px"
              :error-line="submittedError(detail)?.error_line" :error-text="submittedError(detail)?.error" />
            <div v-if="detail.test_results?.length" class="test-results"><article v-for="test in detail.test_results" :key="test.index" :class="test.passed ? 'test-pass' : 'test-fail'"><strong>用例 {{ test.index }} · {{ test.passed ? '通过' : '未通过' }}{{ test.hidden ? '（隐藏）' : '' }}</strong><template v-if="!test.hidden"><small>输入：{{ test.input || '空' }}</small><small>期望：{{ test.expected_output || '运行无报错且有非空输出' }}</small><small>实际：{{ test.actual_output || '空' }}</small><small v-if="!test.passed && !test.error && !test.expected_output" class="wrong">未产生标准输出，请使用 print 输出结果</small><small v-if="test.error">错误：{{ test.error }}</small></template></article></div><small>{{ detail.explanation || '暂无解析' }}</small></li></ol>

          <section v-if="wrongDetails.length" class="ai-tutor-panel" aria-live="polite">
            <header><div><p class="eyebrow">AI WRONG-ANSWER COACH</p><h2>小叮当错题辅导</h2></div><span>{{ wrongDetails.length }} 道错题</span></header>
            <div v-if="tutoringLoading" class="tutor-loading"><i /><i /><i /><span>正在分析错因并生成针对性练习…</span></div>
            <div v-else-if="tutoringError" class="tutor-error"><p>{{ tutoringError }}</p><button class="button ghost" @click="loadTutoring(result)">重新生成</button></div>
            <template v-else-if="tutoring">
              <article class="cause-card"><small>错因分析</small><p>{{ tutoring.cause_analysis }}</p></article>
              <section class="knowledge-section"><h3>推荐复习知识点</h3><div class="point-grid"><article v-for="point in tutoring.recommended_points" :key="point.knowledge_point_id"><strong>{{ point.title }}</strong><small>{{ point.code }}</small><p>{{ point.reason }}</p></article><p v-if="!tutoring.recommended_points.length" class="muted">当前课程尚未发布可推荐的知识点。</p></div></section>
              <section class="targeted-section"><h3>针对性练习</h3><article v-for="(exercise, index) in tutoring.generated_exercises" :key="`${exercise.prompt}-${index}`" class="targeted-question"><strong>{{ index + 1 }}. {{ exercise.prompt }}</strong><label v-for="option in exercise.options" :key="option" class="option"><input v-model="exerciseAnswers[index]" type="radio" :name="`tutor-${tutoring.id}-${index}`" :value="option" :disabled="revealedExercises.includes(index)" />{{ option }}</label><button v-if="!revealedExercises.includes(index)" class="button ghost compact" :disabled="!exerciseAnswers[index]" @click="revealExercise(index)">检查答案</button><div v-else class="exercise-result" :class="exerciseAnswers[index] === exercise.answer ? 'correct-result' : 'wrong-result'"><strong>{{ exerciseAnswers[index] === exercise.answer ? '回答正确' : `正确答案：${exercise.answer}` }}</strong><p>{{ exercise.explanation }}</p></div></article></section>
              <section class="review-section"><h3>复习建议</h3><ol><li v-for="(advice, index) in tutoring.review_advice" :key="advice"><span>{{ index + 1 }}</span><p>{{ advice }}</p></li></ol></section>
              <section class="tutor-dialogue"><div class="dialogue-heading"><div><h3>继续问小叮当</h3><p>可以针对本次错题追问步骤、概念或解题方法，回答会自动带入本次错题上下文。</p></div><span>{{ followUps.length }} 次追问</span></div><div v-if="followUps.length" class="follow-up-list"><article v-for="item in followUps" :key="item.id"><div class="follow-question"><small>我的追问</small><p>{{ item.question }}</p></div><div class="follow-answer"><small>小叮当 · {{ item.model_name }}</small><p>{{ item.answer || '本次回答生成失败，请稍后重新提问。' }}</p><div v-if="item.citations.length" class="follow-citations"><span v-for="source in item.citations" :key="source.knowledge_point_id">{{ source.code }} · {{ source.title }}</span></div></div></article></div><p v-if="followUpError" class="follow-up-error">{{ followUpError }}</p><form class="follow-up-form" @submit.prevent="askFollowUp"><textarea v-model="followUpQuestion" maxlength="800" rows="3" placeholder="例如：为什么这里要先通分？能再用一个简单例子说明吗？" :disabled="followUpLoading" /><div><small>最多 800 字；追问只用于辅导，不会修改练习成绩。</small><button class="button primary compact" :disabled="followUpLoading || !followUpQuestion.trim()">{{ followUpLoading ? '回答生成中…' : '发送追问' }}</button></div></form></section>
              <footer>由 {{ tutoring.model_name }} 生成 · 结果用于学习辅助，请结合课程资料核对</footer>
            </template>
          </section>

          <button v-if="!result.passed && selected.can_attempt" class="button primary" @click="retryPractice">再次尝试</button>
        </section>
      </section>

      <section v-if="!selected" class="card panel table-wrap"><p v-if="loading" class="muted">正在加载练习…</p><table v-else class="data-table"><thead><tr><th>练习</th><th>课程 / 班级</th><th>规则</th><th>{{ isManager ? '参与情况' : '我的结果' }}</th><th>操作</th></tr></thead><tbody><tr v-for="item in practices" :key="item.id"><td><strong>{{ item.title }}</strong><br /><small :class="{ 'missing-link': !item.catalog_path }">{{ item.question_count }} 题 · {{ item.catalog_path?.display_name || '待补充三级知识点' }}</small></td><td>{{ item.course_name }}<br /><small>{{ item.learning_class_name }}</small></td><td>及格 {{ item.pass_score }}%<br /><small>不限次数 · {{ dateText(item.due_at) }}</small></td><td><template v-if="isManager"><span class="status" :class="{ off: item.status !== 'published' }">{{ item.status === 'draft' ? '草稿' : item.status === 'published' ? '已发布' : '已关闭' }}</span><br /><small>{{ item.participant_count }} 人 / {{ item.attempt_count }} 次</small></template><template v-else><span class="status" :class="{ off: !item.my_latest_attempt?.passed }">{{ item.my_latest_attempt ? (item.my_latest_attempt.passed ? `已通过 ${item.my_latest_attempt.percentage}%` : `未通过 ${item.my_latest_attempt.percentage}%`) : '未作答' }}</span><br /><small>已尝试 {{ item.my_attempt_count }} 次 · 不限次数</small></template></td><td><div class="actions"><template v-if="isManager"><button class="button ghost compact" @click="manageQuestions(item)">题目</button><button class="button ghost compact" @click="showAttemptStats(item)">统计</button><button class="button ghost compact" :disabled="exporting" @click="exportClass(item)">导出</button><button class="button ghost compact" @click="editPractice(item)">编辑</button><button v-if="item.status !== 'closed'" class="button danger compact" @click="closePractice(item)">关闭</button></template><button v-else class="button primary compact" :disabled="!item.can_attempt && !item.my_latest_attempt && !hasPendingGrade(item.id)" @click="startPractice(item)">{{ hasPendingGrade(item.id) ? '查看判分进度' : item.my_latest_attempt ? '查看结果与辅导' : item.can_attempt ? '开始练习' : '不可作答' }}</button></div></td></tr><tr v-if="!practices.length"><td colspan="5" class="muted">暂无可访问的练习。</td></tr></tbody></table></section>
    </div>
  </AppShell>
</template>

<style scoped>
.practice-main { width: 100%; }.page-heading,.section-heading{display:flex;align-items:end;justify-content:space-between;gap:20px;margin-bottom:28px}.section-heading{align-items:start}.section-heading h2{margin:0 0 6px}.section-heading p{margin:0}.card{margin-bottom:24px}.compact{padding:7px 10px;font-size:12px}small{color:#718697}.question-layout{display:grid;grid-template-columns:1.1fr .9fr;gap:22px}.question-layout h2{margin:0}.question-list{padding-left:20px}.question-list li{padding:12px 0;border-bottom:1px solid #e7eef2}.question-list li strong,.question-list li small{display:block;margin-bottom:7px}.answer-panel>p{white-space:pre-wrap}.answer-question{padding:18px 0;border-bottom:1px solid #e7eef2}.answer-question h3{font-size:17px}.option{display:flex;align-items:center;gap:10px;padding:9px 12px;margin:7px 0;border:1px solid #dce7ed;border-radius:9px}.option input{width:auto}.score-summary{display:flex;align-items:center;gap:18px;padding:20px;border-radius:14px;background:#e8f7ee;color:#176b42}.score-summary.failed{background:#fff0ec;color:#923b27}.score-summary strong{font-size:34px}.score-summary span{font-weight:700}.result-list li{padding:14px 0}.correct{color:#176b42}.wrong{color:#923b27}.history-title{margin-top:28px}@media(max-width:900px){.question-layout{grid-template-columns:1fr}}@media(max-width:680px){.page-heading,.section-heading{align-items:stretch;flex-direction:column}}
.readiness-panel{display:grid;grid-template-columns:minmax(240px,1fr) auto auto;gap:20px;align-items:center;padding:18px 22px}.readiness-panel h2{margin:3px 0}.readiness-panel p{margin:0;color:#738197;font-size:11px}.readiness-metrics{display:flex;flex-wrap:wrap;gap:8px}.readiness-metrics span{padding:6px 9px;border-radius:999px;color:#9a4f2e;background:#fff0e8;font-size:10px;font-weight:800}.readiness-metrics span.ready{color:#176b42;background:#e7f7ee}.locked-panel{color:#6b4f20;background:#fff8e7}.locked-panel h2{margin-top:0}.missing-link,.answer-warning{color:#a36213!important;font-weight:700}.attempt-history{display:flex;align-items:center;flex-wrap:wrap;gap:8px;margin:14px 0}.attempt-history>span{color:#718197;font-size:11px;font-weight:800}.attempt-history button{padding:6px 9px;border:1px solid #dce4ec;border-radius:999px;color:#52627a;background:#fff;font-size:10px}.attempt-history button.active{border-color:#5269db;color:#fff;background:#5269db}@media(max-width:900px){.readiness-panel{grid-template-columns:1fr}.readiness-panel>.actions{justify-content:flex-start}}
.inline-check{display:flex;align-items:center;gap:8px;margin-top:9px}.inline-check input{width:auto}.starter-danger{margin:8px 0;padding:9px 12px;border-radius:9px;background:#fff0f2;color:#a3263d;font-size:12px;font-weight:700}.test-heading{display:flex;align-items:center;justify-content:space-between;gap:12px}.test-case{display:grid;grid-template-columns:1fr 1fr;gap:9px;margin-top:10px;padding:12px;border:1px solid #dce7ed;border-radius:11px}.test-case strong{grid-column:1/-1}.test-case textarea{min-height:76px;font-family:ui-monospace,SFMono-Regular,Consolas,monospace}.text-answer,.code-answer textarea{width:100%;box-sizing:border-box;border:1px solid #bfd0db;border-radius:9px;padding:11px;font:inherit}.strict-code-editor,.code-answer textarea{min-height:150px;background:#15202b!important;color:#edf5f7!important;font-family:ui-monospace,SFMono-Regular,Consolas,monospace!important;line-height:1.55;tab-size:4;white-space:pre}.code-answer textarea{border-radius:0 0 9px 9px}.code-note{padding:9px 11px;border-radius:9px 9px 0 0;background:#243744;color:#c9d8df;font-size:11px}.test-results{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin:10px 0}.test-results article{padding:10px;border-radius:9px}.test-results article>strong,.test-results article>small{display:block;margin:3px 0;white-space:pre-wrap}.test-pass{background:#e8f7ee}.test-fail{background:#fff0ec}@media(max-width:680px){.test-case,.test-results{grid-template-columns:1fr}}
.ai-tutor-panel{margin:24px 0;padding:22px;border:1px solid #dce4ff;border-radius:18px;background:linear-gradient(145deg,#f8faff,#f4f1ff)}.ai-tutor-panel>header{display:flex;align-items:center;justify-content:space-between;gap:16px;margin-bottom:16px}.ai-tutor-panel>header h2{margin:3px 0 0;font-size:19px}.ai-tutor-panel>header>span{padding:6px 10px;border-radius:999px;color:#5269db;background:#e7ecff;font-size:11px;font-weight:800}.tutor-loading{display:flex;align-items:center;gap:6px;padding:26px;color:#65738a}.tutor-loading i{width:8px;height:8px;border-radius:50%;background:#5269db;animation:tutor-pulse .9s infinite alternate}.tutor-loading i:nth-child(2){animation-delay:.2s}.tutor-loading i:nth-child(3){animation-delay:.4s}.tutor-loading span{margin-left:7px}.tutor-error{display:flex;align-items:center;justify-content:space-between;gap:16px;padding:15px;border-radius:12px;color:#9d3345;background:#fff0f2}.tutor-error p{margin:0}.cause-card{padding:17px;border-radius:13px;background:#fff;box-shadow:0 6px 18px rgba(45,61,120,.06)}.cause-card small{color:#5269db;font-weight:900}.cause-card p{margin:8px 0 0;line-height:1.75}.knowledge-section,.targeted-section,.review-section{margin-top:20px}.knowledge-section h3,.targeted-section h3,.review-section h3{font-size:15px}.point-grid{display:grid;grid-template-columns:repeat(2,1fr);gap:10px}.point-grid article{padding:14px;border:1px solid #e1e7f5;border-radius:12px;background:#fff}.point-grid strong,.point-grid small{display:block}.point-grid small{margin-top:3px;color:#7b66d9}.point-grid p{margin:8px 0 0;color:#617087;font-size:11px;line-height:1.6}.targeted-question{margin:10px 0;padding:17px;border-radius:13px;background:#fff}.targeted-question>strong{display:block;margin-bottom:10px}.exercise-result{margin-top:12px;padding:12px;border-radius:10px}.exercise-result p{margin:6px 0 0;line-height:1.65}.correct-result{color:#176b42;background:#e8f7ee}.wrong-result{color:#923b27;background:#fff0ec}.review-section ol{list-style:none;margin:0;padding:0}.review-section li{display:flex;align-items:flex-start;gap:10px;margin:8px 0;padding:11px;border-radius:10px;background:rgba(255,255,255,.72)}.review-section li span{display:grid;place-items:center;flex:0 0 auto;width:23px;height:23px;border-radius:7px;color:#fff;background:#5269db;font-size:10px;font-weight:800}.review-section li p{margin:2px 0}.ai-tutor-panel>footer{margin-top:18px;color:#8a95a6;font-size:10px;text-align:right}@keyframes tutor-pulse{to{opacity:.25;transform:translateY(-2px)}}
.tutor-dialogue{margin-top:20px;padding:16px;border:1px solid #dfe5f5;border-radius:13px;background:#fff}.dialogue-heading{display:flex;align-items:flex-start;justify-content:space-between;gap:12px}.dialogue-heading h3{margin:0 0 4px;font-size:15px}.dialogue-heading p{margin:0;color:#748298;font-size:11px}.dialogue-heading>span{flex:0 0 auto;padding:5px 8px;border-radius:999px;color:#5269db;background:#edf1ff;font-size:10px;font-weight:800}.follow-up-list{display:grid;gap:12px;margin-top:15px}.follow-up-list article{display:grid;gap:8px}.follow-question,.follow-answer{padding:11px 13px;border-radius:11px}.follow-question{justify-self:end;max-width:82%;background:#edf1ff}.follow-answer{max-width:92%;background:#f5f7fa}.follow-question small,.follow-answer small{font-weight:800}.follow-question p,.follow-answer p{margin:5px 0 0;line-height:1.65;white-space:pre-wrap}.follow-citations{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}.follow-citations span{padding:3px 7px;border-radius:999px;color:#596b83;background:#fff;font-size:9px}.follow-up-error{padding:9px 11px;border-radius:9px;color:#9d3345;background:#fff0f2}.follow-up-form{display:grid;gap:8px;margin-top:14px}.follow-up-form textarea{width:100%;box-sizing:border-box;padding:10px;border:1px solid #d7dfeb;border-radius:9px;resize:vertical}.follow-up-form>div{display:flex;align-items:center;justify-content:space-between;gap:12px}.follow-up-form small{color:#8793a5}
.code-workspace{display:grid;gap:9px}.code-toolbar{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}.code-note{padding:6px 10px;border-radius:8px;background:#eef3f9;color:#41566c;font-size:12px;font-weight:700}.code-input-label{font-size:12px;font-weight:700;color:#52627a}.code-input{min-height:60px;font-family:ui-monospace,SFMono-Regular,Consolas,monospace}.code-output{padding:12px;border-radius:10px;background:#f2f5f9}.code-output pre{max-height:230px;overflow:auto;margin:6px 0;white-space:pre-wrap;overflow-wrap:anywhere;font-family:ui-monospace,SFMono-Regular,Consolas,monospace}
@media(max-width:680px){.ai-tutor-panel{padding:16px}.ai-tutor-panel>header,.tutor-error{align-items:flex-start;flex-direction:column}.point-grid{grid-template-columns:1fr}.targeted-question{padding:14px}.dialogue-heading,.follow-up-form>div{align-items:flex-start;flex-direction:column}.follow-question,.follow-answer{max-width:100%}}
</style>
