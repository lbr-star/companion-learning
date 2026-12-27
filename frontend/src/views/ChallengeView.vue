<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import AppShell from '../components/AppShell.vue'
import CourseCatalogSelector from '../components/CourseCatalogSelector.vue'
import ChallengeImportPanel from '../components/ChallengeImportPanel.vue'
import ProgrammingDatasetManager from '../components/ProgrammingDatasetManager.vue'
import ProgrammingPreview from '../components/ProgrammingPreview.vue'
import StudentCodeHistory from '../components/StudentCodeHistory.vue'
import StudentDatasetBar from '../components/StudentDatasetBar.vue'
import { confirmProgrammingWarnings, type OutputRules, type ProgrammingDatasetItem } from '../api/practice'
import PythonCodeEditor from '../components/PythonCodeEditor.vue'
import { ApiError } from '../api/client'
import { challengeApi, type ChallengeAttempt, type ChallengeCampaign, type ChallengeCodeOutput, type ChallengeHistoryDetail, type ChallengeHistoryRow, type ChallengeImportSummary, type ChallengeLevel, type ChallengePayload, type ChallengeProgressRow, type ChallengePublication } from '../api/challenge'
import { learningApi, type Course, type Paginated } from '../api/learning'
import type { ProgrammingTestCase, Question, QuestionPayload, QuestionType } from '../api/practice'
import { useAuthStore } from '../stores/auth'

import { useCodeDrafts } from '../python/drafts'
import { usePythonPreview } from '../python/preview'
import { useJudge } from '../api/judge'

const { serverTrial, trialStatus, stopPreview, preview: runPreview } = usePythonPreview()
const { draftStatus, loadDraft, saveDraft, resetDraft } = useCodeDrafts('challenge')
const { queueStatus, pending, submit: submitQueued } = useJudge<ChallengeAttempt>()
const datasetCache = ref<Record<number, ProgrammingDatasetItem[]>>({})
const studentAttempts = ref<ChallengeAttempt[]>([])
const auth = useAuthStore()
const isManager = computed(() => auth.user?.role === 'admin' || auth.user?.role === 'teacher')
const campaigns = ref<ChallengeCampaign[]>([])
const courses = ref<Course[]>([])
const selected = ref<ChallengeCampaign | null>(null)
const selectedLevel = ref<ChallengeLevel | null>(null)
const levels = ref<ChallengeLevel[]>([])
const questions = ref<Question[]>([])
const progressRows = ref<ChallengeProgressRow[]>([])
const progressPublicationId = ref(0)
const history = ref<Paginated<ChallengeHistoryRow> | null>(null)
const historyDetail = ref<ChallengeHistoryDetail | null>(null)
const historyFilters = reactive({ class_id: '', student: '', level: '' })
const appliedHistoryFilters = ref({ ...historyFilters })
const historyFiltersDirty = computed(() => historyFilters.class_id !== appliedHistoryFilters.value.class_id
  || historyFilters.student.trim() !== appliedHistoryFilters.value.student.trim()
  || historyFilters.level.trim() !== appliedHistoryFilters.value.level.trim())
const loadingHistory = ref(false)
const campaignPage = ref(1)
const campaignPages = ref(1)
const showArchived = ref(false)
const result = ref<ChallengeAttempt | null>(null)
const answers = reactive<Record<string, string | string[]>>({})
const codeInputs = ref<Record<number, string>>({})
const codeOutputs = ref<Record<number, ChallengeCodeOutput>>({})
const runningQuestion = ref<number | null>(null)
const loading = ref(true)
const saving = ref(false)
const exporting = ref(false)
const message = ref('')
const errorMessage = ref('')
const mode = ref<'list' | 'campaign' | 'import' | 'publish' | 'levels' | 'questions' | 'play' | 'progress' | 'history'>('list')
const publishClassIds = ref<number[]>([])
const editingCampaignId = ref<number | null>(null)
const editingQuestionId = ref<number | null>(null)
const form = reactive({
  course: 0, learning_class: 0, knowledge_point: 0, title: '', story: '', two_star_score: '75.00',
  three_star_score: '90.00', status: 'draft' as ChallengePayload['status'],
})
const levelForm = reactive({ title: '', story: '', order: 1, pass_score: '60.00', max_attempts: 0, points_reward: 100 })
const preview = ref<InstanceType<typeof ProgrammingPreview>>()
const outputRules = ref<OutputRules>({})
const useStarterCode = ref(false)
const questionForm = reactive({
  question_type: 'single_choice' as QuestionType, prompt: '', options_text: '', correct_answer: '',
  correct_answers_text: '', case_sensitive: false, strict_code: false, test_cases: [] as ProgrammingTestCase[],
  starter_code: '', explanation: '', points: '10.00', order: 1,
})
const selectedCourse = computed(() => courses.value.find((item) => item.id === form.course) ?? null)
const campaignClassLocked = computed(() => !!editingCampaignId.value && !!selected.value
  && (selected.value.status !== 'draft' || !!selected.value.publication_group || selected.value.participant_count > 0))
const selectedPublications = computed(() => selected.value?.publications ?? [])
const progressPublication = computed(() => selectedPublications.value.find((item) => item.id === progressPublicationId.value))
const otherClasses = computed(() => {
  const campaign = selected.value
  if (!campaign) return []
  const assigned = new Set(selectedPublications.value.filter((item) => item.status !== 'draft').map((item) => item.learning_class_id))
  return courses.value.find((course) => course.id === campaign.course_id)?.classes
    .filter((item) => !assigned.has(item.id)) ?? []
})
const choiceOptions = computed(() => questionForm.options_text.split('\n').map((item) => item.trim()).filter(Boolean))
const questionLocked = computed(() => Boolean(
  selected.value && selectedLevel.value && selectedLevel.value.question_count > 0
  && (selected.value.status === 'closed' || selectedLevel.value.attempt_count > 0),
))

function errorText(error: unknown) {
  if (!(error instanceof ApiError)) return '操作失败，请稍后重试'
  const detail = Object.values(error.details)[0]
  return Array.isArray(detail) ? String(detail[0]) : error.message
}
function typeText(type: QuestionType) {
  return ({ single_choice: '单选题', multiple_choice: '多选题', true_false: '判断题', fill_blank: '填空题', short_answer: '简答题', programming: 'Python 编程题' })[type]
}
function displayAnswer(value: string | string[]) {
  return Array.isArray(value) ? value.join('、') : value || '未作答'
}
function clearFeedback() { message.value = ''; errorMessage.value = '' }
async function load(page = campaignPage.value) {
  loading.value = true; clearFeedback()
  try {
    const data = await challengeApi.campaigns(isManager.value, page, showArchived.value)
    campaigns.value = data.items
    campaignPage.value = data.page
    campaignPages.value = data.pages
    if (isManager.value && !courses.value.length) courses.value = (await learningApi.courses()).items
  } catch (error) { errorMessage.value = errorText(error) }
  finally { loading.value = false }
}
function newCampaign() {
  const course = courses.value[0]
  editingCampaignId.value = null
  Object.assign(form, { course: course?.id ?? 0, learning_class: course?.classes[0]?.id ?? 0, knowledge_point: 0, title: '', story: '', two_star_score: '75.00', three_star_score: '90.00', status: 'draft' })
  mode.value = 'campaign'; selected.value = null
}
function openImportCampaign() {
  clearFeedback()
  selected.value = null
  mode.value = 'import'
}
async function handleImportedCampaign(payload: {
  campaigns: ChallengeCampaign[]
  campaign: ChallengeCampaign | null
  summary: ChallengeImportSummary
}) {
  showArchived.value = false
  await load(1)
  if (payload.campaigns.length === 1 && payload.campaign) {
    const fresh = campaigns.value.find((item) => item.id === payload.campaign!.id) ?? payload.campaign
    await manageLevels(fresh)
    message.value = `已导入闯关草稿「${fresh.title}」（${payload.summary.level_count} 关 / ${payload.summary.question_count} 题）。请复核关卡或试运行编程题后，再返回列表点击「发布班级」正式上线。`
    return
  }
  mode.value = 'list'
  selected.value = null
  message.value = `已一次性导入 ${payload.campaigns.length} 个闯关主题草稿（共 ${payload.summary.level_count} 关 / ${payload.summary.question_count} 题），当前均为草稿状态。请逐个核对知识点、关卡与编程题后，再分别点击「发布班级」正式上线。`
}
function editCampaign(item: ChallengeCampaign) {
  editingCampaignId.value = item.id
  Object.assign(form, { course: item.course_id, learning_class: item.learning_class_id, knowledge_point: item.knowledge_point_id ?? 0, title: item.title, story: item.story, two_star_score: item.two_star_score, three_star_score: item.three_star_score, status: item.status })
  mode.value = 'campaign'; selected.value = item
}
function courseChanged() {
  form.learning_class = selectedCourse.value?.classes[0]?.id ?? 0
  form.knowledge_point = 0
}
async function saveCampaign() {
  saving.value = true; clearFeedback()
  try {
    if (editingCampaignId.value && form.status === 'published'
      && !await confirmProgrammingWarnings('challenges', editingCampaignId.value)) return
    const payload: ChallengePayload = {
      ...form,
      knowledge_point: form.knowledge_point || null,
      title: form.title.trim(),
      story: form.story.trim(),
    }
    if (editingCampaignId.value) await challengeApi.update(editingCampaignId.value, payload)
    else await challengeApi.create(payload)
    mode.value = 'list'; selected.value = null; await load()
    message.value = editingCampaignId.value ? '闯关主题已更新' : '闯关主题已创建，请继续配置关卡'
  } catch (error) { errorMessage.value = errorText(error) }
  finally { saving.value = false }
}
function openPublishCampaign(item: ChallengeCampaign) {
  selected.value = item
  publishClassIds.value = item.status === 'draft' ? [item.learning_class_id] : []
  mode.value = 'publish'
  clearFeedback()
}
async function publishCampaignToClasses() {
  if (!selected.value || !publishClassIds.value.length || saving.value) return
  saving.value = true; clearFeedback()
  try {
    if (!await confirmProgrammingWarnings('challenges', selected.value.id)) return
    const result = await challengeApi.publishToClasses(selected.value.id, publishClassIds.value)
    await load()
    selected.value = campaigns.value.find((item) => item.id === selected.value?.id) ?? selected.value
    publishClassIds.value = []
    message.value = result.published_class_ids.length
      ? `已发布到 ${result.published_class_ids.length} 个班级${result.existing_class_ids.length ? `，${result.existing_class_ids.length} 个班级已有该闯关` : ''}`
      : '所选班级已有该闯关'
  } catch (error) { errorMessage.value = errorText(error) }
  finally { saving.value = false }
}
async function setPublicationStatus(item: ChallengePublication) {
  if (saving.value) return
  const closing = item.status === 'published'
  if (closing && !window.confirm(`确定关闭 ${item.learning_class_name} 的闯关吗？`)) return
  saving.value = true; clearFeedback()
  try {
    if (closing) await challengeApi.close(item.id)
    else if (await confirmProgrammingWarnings('challenges', item.id)) await challengeApi.update(item.id, { status: 'published' })
    else return
    await load()
    selected.value = campaigns.value.find((row) => row.id === selected.value?.id) ?? selected.value
    message.value = `${item.learning_class_name}的闯关已${closing ? '关闭' : '开放'}`
  }
  catch (error) { errorMessage.value = errorText(error) }
  finally { saving.value = false }
}
async function deleteCampaign(item: ChallengeCampaign) {
  if (saving.value || !window.confirm(`确定移除“${item.title}”吗？该任务将从所有发布班级的学生端移除。已有闯关记录仍可在「已移除任务」查看。`)) return
  saving.value = true
  clearFeedback()
  try {
    await challengeApi.remove(item.id)
    campaigns.value = campaigns.value.filter((campaign) => campaign.id !== item.id)
    await load(campaigns.value.length ? campaignPage.value : Math.max(1, campaignPage.value - 1))
    message.value = '任务已移除。历史成绩和作答可在「已移除任务」查看。'
  } catch (error) { errorMessage.value = errorText(error) }
  finally { saving.value = false }
}
async function restoreCampaign(item: ChallengeCampaign) {
  if (saving.value || !window.confirm(`将“${item.title}”恢复到任务列表？原来开放的班级会先恢复为关闭状态。`)) return
  saving.value = true; clearFeedback()
  try {
    await challengeApi.restore(item.id)
    showArchived.value = false
    await load(1)
    message.value = '任务已恢复，可在「发布班级」里重新开放。'
  } catch (error) { errorMessage.value = errorText(error) }
  finally { saving.value = false }
}
async function toggleArchived() {
  if (loading.value || saving.value) return
  showArchived.value = !showArchived.value
  await load(1)
}
function resetLevelForm() {
  Object.assign(levelForm, { title: '', story: '', order: levels.value.length + 1, pass_score: '60.00', max_attempts: 0, points_reward: 100 })
}
async function manageLevels(item: ChallengeCampaign) {
  selected.value = item; selectedLevel.value = null; mode.value = 'levels'; clearFeedback()
  try { levels.value = await challengeApi.levels(item.id); resetLevelForm() }
  catch (error) { errorMessage.value = errorText(error) }
}
async function saveLevel() {
  if (!selected.value) return
  saving.value = true; clearFeedback()
  try {
    await challengeApi.createLevel(selected.value.id, { ...levelForm, title: levelForm.title.trim(), story: levelForm.story.trim() })
    levels.value = await challengeApi.levels(selected.value.id); resetLevelForm(); message.value = '关卡已创建'; await load()
  } catch (error) { errorMessage.value = errorText(error) }
  finally { saving.value = false }
}
async function deleteLevel(item: ChallengeLevel) {
  if (!selected.value || !window.confirm(`确定删除“${item.title}”吗？`)) return
  try { await challengeApi.deleteLevel(selected.value.id, item.id); levels.value = await challengeApi.levels(selected.value.id); resetLevelForm(); await load() }
  catch (error) { errorMessage.value = errorText(error) }
}
function resetQuestionForm() {
  editingQuestionId.value = null
  outputRules.value = {}
  useStarterCode.value = false
  Object.assign(questionForm, { question_type: 'single_choice', prompt: '', options_text: '', correct_answer: '', correct_answers_text: '', case_sensitive: false, strict_code: false, test_cases: [], starter_code: '', explanation: '', points: '10.00', order: questions.value.length + 1 })
}
function editQuestion(item: Question) {
  if (questionLocked.value) return
  editingQuestionId.value = item.id
  outputRules.value = item.question_type === 'programming' ? { ...item.answer_config } : {}
  useStarterCode.value = Boolean(item.starter_code?.trim())
  Object.assign(questionForm, {
    question_type: item.question_type,
    prompt: item.prompt,
    options_text: ['single_choice', 'multiple_choice'].includes(item.question_type) ? item.options.join('\n') : '',
    correct_answer: item.correct_answer ?? '',
    correct_answers_text: item.answer_config?.accepted_answers?.join('\n') ?? '',
    case_sensitive: item.answer_config?.case_sensitive ?? false,
    strict_code: item.answer_config?.strict_code ?? false,
    test_cases: (item.test_cases ?? []).map((test) => ({ ...test })),
    starter_code: item.starter_code ?? '',
    explanation: item.explanation ?? '',
    points: item.points,
    order: item.order,
  })
}
function questionAnswerText(item: Question) {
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
async function manageQuestions(level: ChallengeLevel) {
  if (!selected.value) return
  selectedLevel.value = level; mode.value = 'questions'; clearFeedback()
  questions.value = []
  try {
    questions.value = await challengeApi.questions(selected.value.id, level.id)
    level.question_count = questions.value.length
    resetQuestionForm()
  }
  catch (error) { errorMessage.value = errorText(error) }
}
async function refreshQuestions() {
  if (!selected.value || !selectedLevel.value) return
  try { questions.value = await challengeApi.questions(selected.value.id, selectedLevel.value.id) }
  catch { /* ignore refresh error */ }
}
function addTestCase() { if (questionForm.test_cases.length < 20) questionForm.test_cases.push({ input: '', expected_output: '', is_hidden: false }) }
async function saveQuestion() {
  if (questionForm.question_type === 'programming' && preview.value && !preview.value.confirmSave()) return
  if (!selected.value || !selectedLevel.value || saving.value || questionLocked.value) return
  saving.value = true; clearFeedback()
  const options = questionForm.options_text.split('\n').map((item) => item.trim()).filter(Boolean)
  const textAnswerType = ['fill_blank', 'short_answer'].includes(questionForm.question_type)
  const accepted = textAnswerType && questionForm.strict_code
    ? [questionForm.correct_answers_text]
    : questionForm.correct_answers_text.split('\n').map((item) => item.trim()).filter(Boolean)
  const payload: QuestionPayload = {
    question_type: questionForm.question_type, prompt: questionForm.prompt.trim(),
    options: ['single_choice', 'multiple_choice'].includes(questionForm.question_type) ? options : [],
    correct_answer: questionForm.correct_answer.trim(),
    answer_config: questionForm.question_type === 'programming' ? outputRules.value : ['multiple_choice', 'fill_blank', 'short_answer'].includes(questionForm.question_type) ? { accepted_answers: accepted, case_sensitive: questionForm.strict_code ? true : questionForm.case_sensitive, strict_code: textAnswerType && questionForm.strict_code } : {},
    test_cases: questionForm.question_type === 'programming' ? questionForm.test_cases : [],
    programming_language: questionForm.question_type === 'programming' ? 'python' : '',
    starter_code: questionForm.question_type === 'programming' && useStarterCode.value ? questionForm.starter_code : '',
    explanation: questionForm.explanation.trim(), points: questionForm.points, order: questionForm.order,
  }
  if (payload.question_type === 'programming' && preview.value) payload.answer_config = preview.value.rulesToSave()
  try {
    if (editingQuestionId.value) {
      await challengeApi.updateQuestion(
        selected.value.id, selectedLevel.value.id, editingQuestionId.value, payload,
      )
    } else {
      await challengeApi.createQuestion(selected.value.id, selectedLevel.value.id, payload)
    }
    questions.value = await challengeApi.questions(selected.value.id, selectedLevel.value.id)
    selectedLevel.value.question_count = questions.value.length
    const notice = editingQuestionId.value ? '题目已更新' : '题目已添加'
    resetQuestionForm(); await load(); message.value = notice
  } catch (error) { errorMessage.value = errorText(error) }
  finally { saving.value = false }
}
async function deleteQuestion(item: Question) {
  const campaign = selected.value
  const level = selectedLevel.value
  if (!campaign || !level || saving.value || !window.confirm('确定移除这道题吗？使用这套关卡的班级后续将不再作答此题，已有作答和成绩会保留。')) return
  saving.value = true; clearFeedback()
  try {
    await challengeApi.deleteQuestion(campaign.id, level.id, item.id)
    questions.value = questions.value.filter((question) => question.id !== item.id)
    level.question_count = questions.value.length
    if (editingQuestionId.value === item.id || editingQuestionId.value === null) resetQuestionForm()
    message.value = '题目已移除，历史作答已保留'
  }
  catch (error) { errorMessage.value = errorText(error) }
  finally { saving.value = false }
}
async function openStudentCampaign(item: ChallengeCampaign) {
  selected.value = item; selectedLevel.value = null; result.value = null; mode.value = 'levels'; clearFeedback()
  studentAttempts.value = []
  try {
    const progress = await challengeApi.studentProgress(item.id)
    levels.value = progress.levels
    studentAttempts.value = progress.attempts
  }
  catch (error) { errorMessage.value = errorText(error) }
}
function levelAttempts(levelId: number) {
  return studentAttempts.value.filter((item) => item.level_id === levelId)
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
function diagnostic(questionId: number) {
  const detail = result.value?.result_details.find(item => item.question_id === questionId)
  const test = detail?.answer === stringAnswer(questionId)
    ? detail.test_results?.find(item => !item.hidden && item.error) : undefined
  return codeOutputs.value[questionId] ?? (test && { stderr: test.error, error_line: test.error_line })
}
function resetStarterCode(question: Question) {
  const starter = question.starter_code ?? ''
  if (stringAnswer(question.id) !== starter && !window.confirm('确定放弃当前修改并恢复为老师提供的初始代码模板吗？')) return
  delete codeOutputs.value[question.id]
  answers[String(question.id)] = resetDraft(question.id, starter)
}
async function loadStudentDatasets(questionId: number, includeContent = false) {
  if (!selected.value || !selectedLevel.value) return []
  const cached = datasetCache.value[questionId]
  if (cached && (!includeContent || cached.every((item) => typeof item.content === 'string'))) return cached
  const res = await challengeApi.datasets(selected.value.id, selectedLevel.value.id, questionId, includeContent)
  datasetCache.value[questionId] = res.items
  return res.items
}
function hasPendingGrade(id: number, levelId: number) {
  return Boolean(pending('/challenges/' + id + '/levels/' + levelId + '/submit/'))
}
async function playLevel(level: ChallengeLevel) {
  if (!selected.value || !level.unlocked) return
  selectedLevel.value = level; result.value = null; mode.value = 'play'; clearFeedback()
  questions.value = []
  codeInputs.value = {}
  codeOutputs.value = {}
  datasetCache.value = {}
  Object.keys(answers).forEach((key) => delete answers[key])
  try {
    questions.value = await challengeApi.questions(selected.value.id, level.id)
    questions.value.forEach((item) => {
      answers[String(item.id)] = item.question_type === 'multiple_choice'
        ? []
        : item.question_type === 'programming'
          ? loadDraft(item.id, item.starter_code ?? '')
          : ''
    })
    if (hasPendingGrade(selected.value.id, level.id)) await submitChallenge()
  } catch (error) { errorMessage.value = errorText(error) }
}
async function runCode(questionId: number) {
  const source = answers[String(questionId)]
  if (!selected.value || !selectedLevel.value || saving.value || runningQuestion.value !== null
      || typeof source !== 'string' || !source.trim()) return
  const outputs = codeOutputs.value
  runningQuestion.value = questionId
  delete outputs[questionId]
  clearFeedback()
  try {
    const campaignId = selected.value.id, levelId = selectedLevel.value.id
    const stdin = codeInputs.value[questionId] ?? ''
    const q = questions.value.find((item) => item.id === questionId)
    let datasets: { filename: string; content: string }[] | undefined
    if (!serverTrial.value && q?.datasets?.length) {
      const loaded = await loadStudentDatasets(questionId, true)
      datasets = loaded.map((item) => ({ filename: item.filename, content: item.content ?? '' }))
    }
    outputs[questionId] = await runPreview(
      source, stdin, () => challengeApi.runCode(campaignId, levelId, questionId, source, stdin), datasets,
    )
  } catch (error) {
    if (mode.value === 'play' && outputs === codeOutputs.value) errorMessage.value = errorText(error)
  } finally { runningQuestion.value = null }
}
async function submitChallenge() {
  if (!selected.value || !selectedLevel.value || saving.value || runningQuestion.value !== null) return
  saving.value = true; clearFeedback()
  try {
    const path = '/challenges/' + selected.value.id + '/levels/' + selectedLevel.value.id + '/submit/'
    result.value = questions.value.some(q => q.question_type === 'programming') || pending(path)
      ? await submitQueued(path, answers)
      : await challengeApi.submit(selected.value.id, selectedLevel.value.id, { ...answers })
    Object.assign(answers, result.value.answers)
    codeOutputs.value = {}
    message.value = result.value.passed ? `本次通关 ${result.value.stars} 星，可继续挑战；累计奖励按各关最佳成绩统计` : '本次未通关，可查看解析后再次挑战'
    const progress = await challengeApi.studentProgress(selected.value.id)
    levels.value = progress.levels
    studentAttempts.value = progress.attempts
    await load()
    selected.value = campaigns.value.find((item) => item.id === selected.value?.id) || selected.value
  } catch (error) { errorMessage.value = errorText(error) }
  finally { saving.value = false }
}
async function showProgress(item: ChallengeCampaign) {
  selected.value = item; mode.value = 'progress'; clearFeedback()
  progressPublicationId.value = item.publications?.find((publication) => publication.status === 'published')?.id ?? item.id
  await loadProgress()
}
async function loadProgress() {
  const publicationId = progressPublicationId.value
  progressRows.value = []
  try {
    const data = await challengeApi.managerProgress(publicationId)
    if (mode.value === 'progress' && progressPublicationId.value === publicationId) progressRows.value = data.rows
  } catch (error) { errorMessage.value = errorText(error) }
}
async function openHistory(item: ChallengeCampaign, classId = '', student = '') {
  selected.value = item; mode.value = 'history'; clearFeedback()
  Object.assign(historyFilters, { class_id: classId, student, level: '' })
  await filterHistory()
}
async function filterHistory() {
  appliedHistoryFilters.value = { ...historyFilters }
  await loadHistory(1)
}
async function loadHistory(page: number) {
  const campaignId = selected.value?.id
  if (!campaignId || loadingHistory.value) return
  loadingHistory.value = true; history.value = null; historyDetail.value = null; clearFeedback()
  try {
    const data = await challengeApi.history(campaignId, appliedHistoryFilters.value, page)
    if (mode.value === 'history' && selected.value?.id === campaignId) history.value = data
  } catch (error) { errorMessage.value = errorText(error) }
  finally { loadingHistory.value = false }
}
async function viewAttempt(attemptId: number) {
  const campaignId = selected.value?.id
  if (!campaignId || loadingHistory.value) return
  loadingHistory.value = true; clearFeedback()
  try {
    const detail = await challengeApi.attempt(campaignId, attemptId)
    if (mode.value === 'history' && selected.value?.id === campaignId) historyDetail.value = detail
  } catch (error) { errorMessage.value = errorText(error) }
  finally { loadingHistory.value = false }
}
const recordDateFormat = new Intl.DateTimeFormat('zh-CN', {
  dateStyle: 'short', timeStyle: 'medium', timeZone: 'Asia/Shanghai', hour12: false,
})
async function exportClass(item: ChallengeCampaign, classId = item.learning_class_id) {
  exporting.value = true; clearFeedback()
  try { await challengeApi.exportClass(item.course_id, classId); message.value = '班级学习数据已导出' }
  catch (error) { errorMessage.value = errorText(error) }
  finally { exporting.value = false }
}
async function exportBestResults() {
  if (!selected.value || exporting.value || loadingHistory.value || historyFiltersDirty.value) return
  exporting.value = true; clearFeedback()
  try {
    await challengeApi.exportBestResults(selected.value.id, appliedHistoryFilters.value)
    message.value = '最佳成绩与作答明细已导出'
  } catch (error) { errorMessage.value = errorText(error) }
  finally { exporting.value = false }
}
onMounted(load)
</script>

<template>
  <AppShell :title="isManager ? '闯关游戏管理' : '闯关游戏'" :subtitle="isManager ? '设计独立关卡，查看全班进度并导出数据' : '按顺序解锁关卡，赢取星星、积分与奖章'">
    <header class="page-heading"><div><p class="eyebrow">LEVEL CHALLENGE</p><h1 class="page-title">{{ isManager ? '闯关游戏管理' : '知识闯关地图' }}</h1><p class="muted">练习成绩与闯关奖励相互独立，闯关失败不会影响正式练习。</p></div>
      <div v-if="isManager && mode === 'list'" class="actions">
        <button class="button ghost" :disabled="loading || saving" @click="toggleArchived">{{ showArchived ? '返回任务列表' : '已移除任务' }}</button>
        <button v-if="!showArchived" class="button ghost" :disabled="saving" @click="openImportCampaign">从文件导入</button>
        <button v-if="!showArchived" class="button primary" :disabled="saving" @click="newCampaign">新建闯关主题</button>
      </div>
    </header>
    <p v-if="message && mode !== 'questions'" class="success">{{ message }}</p><p v-if="errorMessage && mode !== 'questions'" class="notice">{{ errorMessage }}</p>

    <ChallengeImportPanel v-if="isManager && mode === 'import'" :courses="courses" @cancel="mode = 'list'" @imported="handleImportedCampaign" />

    <form v-if="isManager && mode === 'campaign'" class="card panel form-grid" @submit.prevent="saveCampaign">
      <div class="form-field"><label>课程</label><select v-model.number="form.course" :disabled="campaignClassLocked" required @change="courseChanged"><option :value="0" disabled>请选择</option><option v-for="course in courses" :key="course.id" :value="course.id">{{ course.name }}</option></select></div>
      <div class="form-field"><label>班级</label><select v-model.number="form.learning_class" :disabled="campaignClassLocked" required><option :value="0" disabled>请选择</option><option v-for="item in selectedCourse?.classes ?? []" :key="item.id" :value="item.id">{{ item.name }}</option></select><small v-if="campaignClassLocked">新增班级请使用「发布到其他班级」。</small></div>
      <CourseCatalogSelector v-model="form.knowledge_point" :course-id="form.course" :required="form.status === 'published'" />
      <div class="form-field full"><label>闯关主题</label><input v-model="form.title" required maxlength="160" /></div><div class="form-field full"><label>故事情境 / 说明</label><textarea v-model="form.story" /></div>
      <div class="form-field"><label>二星分数</label><input v-model="form.two_star_score" type="number" min="0" max="100" step="0.01" required /></div><div class="form-field"><label>三星分数</label><input v-model="form.three_star_score" type="number" min="0" max="100" step="0.01" required /></div>
      <div class="form-field"><label>状态</label><select v-model="form.status"><option value="draft">草稿</option><option value="published">发布</option><option value="closed">关闭</option></select></div>
      <div class="actions form-field full"><button class="button primary" :disabled="saving">保存</button><button type="button" class="button ghost" @click="mode = 'list'; selected = null">取消</button></div>
    </form>

    <form v-if="isManager && mode === 'publish' && selected" class="card panel form-grid" @submit.prevent="publishCampaignToClasses">
      <div class="form-field full"><h2>发布班级</h2><strong>{{ selected.title }}</strong><p class="muted">各班使用同一套关卡和题目，进度按班级记录。</p></div>
      <ul v-if="selectedPublications.some((item) => item.status !== 'draft')" class="publication-list form-field full">
        <li v-for="item in selectedPublications.filter((publication) => publication.status !== 'draft')" :key="item.id">
          <strong>{{ item.learning_class_name }}</strong><small v-if="item.uses_legacy_content">保留旧版关卡</small><span>{{ item.status === 'published' ? '已开放' : '已关闭' }}</span>
          <button type="button" class="button ghost compact" :disabled="saving" @click="setPublicationStatus(item)">{{ item.status === 'published' ? '关闭本班' : '重新开放' }}</button>
        </li>
      </ul>
      <div class="form-field full" role="group" aria-label="选择发布班级">
        <label v-for="item in otherClasses" :key="item.id" class="option"><input v-model="publishClassIds" type="checkbox" :value="item.id" :disabled="saving" />{{ item.name }}</label>
        <p v-if="!otherClasses.length" class="muted">该课程暂无其他可发布的班级。</p>
      </div>
      <div class="actions form-field full"><button class="button primary" :disabled="saving || !publishClassIds.length">发布（{{ publishClassIds.length }} 个班级）</button><button type="button" class="button ghost" :disabled="saving" @click="mode = 'list'; selected = null">返回</button></div>
    </form>

    <section v-if="isManager && mode === 'levels' && selected" class="split-layout">
      <form class="card panel form-grid" @submit.prevent="saveLevel"><div class="form-field full"><h2>{{ selected.title }} · 新建关卡</h2><p class="muted">{{ selected.catalog_path?.display_name || '待补充三级知识点' }}</p></div><div class="form-field"><label>顺序</label><input v-model.number="levelForm.order" type="number" min="1" required /></div><div class="form-field"><label>关卡名</label><input v-model="levelForm.title" required /></div><div class="form-field full"><label>关卡说明</label><textarea v-model="levelForm.story" /></div><div class="form-field"><label>通关分数</label><input v-model="levelForm.pass_score" type="number" min="0" max="100" step="0.01" /></div><div class="form-field"><label>挑战次数</label><input value="不限次数" disabled /></div><div class="form-field"><label>满星积分</label><input v-model.number="levelForm.points_reward" type="number" min="0" /></div><div class="actions form-field full"><button class="button primary" :disabled="saving">添加关卡</button><button type="button" class="button ghost" @click="mode = 'list'; selected = null">返回</button></div></form>
      <div class="card panel"><h2>关卡地图</h2><ol class="level-list"><li v-for="level in levels" :key="level.id"><span class="level-no">{{ level.order }}</span><div><strong>{{ level.title }}</strong><small>{{ level.question_count }} 题 · 通关 {{ level.pass_score }}% · 满星 {{ level.points_reward }} 积分</small></div><div class="actions"><button class="button ghost compact" @click="manageQuestions(level)">配置题目</button><button class="button danger compact" @click="deleteLevel(level)">删除</button></div></li><li v-if="!levels.length" class="muted">暂无关卡，请先创建第一关。</li></ol></div>
    </section>

    <section v-if="isManager && mode === 'questions' && selected && selectedLevel" class="split-layout">
      <form class="card panel form-grid" @submit.prevent="saveQuestion"><div class="form-field full"><h2>{{ selectedLevel.title }} · {{ editingQuestionId ? '编辑题目' : '添加题目' }}</h2><p class="muted">{{ selected.catalog_path?.display_name || '待补充三级知识点' }}</p><p v-if="questionLocked" class="notice">该关卡已有学生作答或已关闭，原题和标准答案已锁定。可移除题目，历史作答会保留。</p></div><div class="form-field"><label>题型</label><select v-model="questionForm.question_type" :disabled="questionLocked"><option value="single_choice">单选题</option><option value="multiple_choice">多选题</option><option value="true_false">判断题</option><option value="fill_blank">填空题</option><option value="short_answer">简答题</option><option value="programming">Python 编程题（按输出判分）</option></select></div><div class="form-field"><label>分值</label><input v-model="questionForm.points" type="number" min="0.01" step="0.01" required :disabled="questionLocked" /></div><div class="form-field full"><label>题目</label><textarea v-model="questionForm.prompt" required :disabled="questionLocked" /></div><div v-if="['single_choice','multiple_choice'].includes(questionForm.question_type)" class="form-field full"><label>选项（每行一个，判分时严格匹配完整文本）</label><textarea v-model="questionForm.options_text" required :disabled="questionLocked" /></div><div v-if="questionForm.question_type === 'true_false'" class="form-field"><label>正确答案</label><select v-model="questionForm.correct_answer" :disabled="questionLocked"><option value="正确">正确</option><option value="错误">错误</option></select></div><div v-else-if="questionForm.question_type === 'single_choice'" class="form-field full"><label>正确答案</label><select v-model="questionForm.correct_answer" required :disabled="questionLocked"><option value="" disabled>请选择正确选项</option><option v-for="option in choiceOptions" :key="option" :value="option">{{ option }}</option></select></div><div v-else-if="['multiple_choice','fill_blank','short_answer'].includes(questionForm.question_type)" class="form-field full"><label>{{ questionForm.question_type === 'multiple_choice' ? '正确选项（每行一个）' : questionForm.strict_code ? '标准代码片段（完整填写，保留缩进和换行）' : '可接受答案（每行一个）' }}</label><PythonCodeEditor v-if="questionForm.question_type !== 'multiple_choice' && questionForm.strict_code" v-model="questionForm.correct_answers_text" min-height="160px" :disabled="questionLocked" placeholder="请输入标准 Python 代码片段" aria-label="标准代码片段" /><textarea v-else v-model="questionForm.correct_answers_text" required :disabled="questionLocked" spellcheck="false" /><template v-if="questionForm.question_type !== 'multiple_choice'"><label class="inline-check"><input v-model="questionForm.strict_code" type="checkbox" :disabled="questionLocked" /> 代码片段格式（适合补全代码，按文本严格匹配）</label><small class="muted">完整程序请选择“Python 编程题”，系统只按测试用例输出判分。</small><label v-if="!questionForm.strict_code" class="inline-check"><input v-model="questionForm.case_sensitive" type="checkbox" :disabled="questionLocked" /> 区分英文大小写</label></template></div><div v-if="questionForm.question_type === 'programming'" class="form-field full"><label class="inline-check"><input v-model="useStarterCode" type="checkbox" :disabled="questionLocked" @change="!useStarterCode && (questionForm.starter_code = '')" /> 为学生预置起始代码框架（⚠️ 学生答题时直接可见，请勿填写标准答案）</label><template v-if="useStarterCode"><p class="starter-danger">⚠️ 注意：此处代码会原样显示在学生代码框里！仅用于提供 import 或 TODO 挖空骨架；验证标答请用下方「教师试运行」，交卷后展示参考代码请填「解析」。</p><PythonCodeEditor v-model="questionForm.starter_code" min-height="150px" :disabled="questionLocked" placeholder="# 仅填写学生可见的起始骨架，切勿写入完整答案&#10;import jieba&#10;&#10;def solve(text):&#10;    # TODO: 请在此补全你的代码&#10;    pass" aria-label="学生初始代码框架" /></template><small v-else class="muted">默认不预置代码，学生从空白编辑器开始编写。</small></div><div v-if="questionForm.question_type === 'programming'" class="form-field full"><div class="test-heading"><label>测试用例（可选，不填则仅校验运行无报错且有非空输出）</label><button type="button" class="button ghost compact" :disabled="questionLocked || questionForm.test_cases.length >= 20" @click="addTestCase">添加用例</button></div><article v-for="(test,index) in questionForm.test_cases" :key="index" class="test-case"><textarea v-model="test.input" placeholder="标准输入（可选）" :disabled="questionLocked" /><textarea v-model="test.expected_output" placeholder="期望输出（可选，留空仅校验无报错且有非空输出）" :disabled="questionLocked" /><label><input v-model="test.is_hidden" type="checkbox" :disabled="questionLocked" /> 隐藏用例</label><button type="button" class="button danger compact" :disabled="questionLocked" @click="questionForm.test_cases.splice(index,1)">移除</button></article><p v-if="!questionForm.test_cases.length || questionForm.test_cases.some((t) => !t.expected_output.trim())" class="missing-link">当前未配置期望输出：提交时将仅校验代码运行无报错且产生非空输出，不会核对输出内容正确性。</p><p v-else class="muted">学生可使用任意正确写法；系统运行代码后按期望输出核对结果。</p></div>
          <ProgrammingDatasetManager v-if="questionForm.question_type === 'programming'" owner-type="challenge"
            :campaign-id="selected.id" :level-id="selectedLevel.id" :question-id="editingQuestionId"
            :disabled="saving || questionLocked" @changed="refreshQuestions" />
          <ProgrammingPreview v-if="questionForm.question_type === 'programming'" ref="preview"
            :key="editingQuestionId ?? 'new'" v-model="outputRules" :cases="questionForm.test_cases" :existing="!!editingQuestionId"
            owner-type="challenge" :question-id="editingQuestionId" :disabled="saving || questionLocked" />
          <div class="form-field"><label>排序</label><input v-model.number="questionForm.order" type="number" min="0" :disabled="questionLocked" /></div><div class="form-field full"><label>解析</label><textarea v-model="questionForm.explanation" :disabled="questionLocked" /></div><div class="actions form-field full"><button v-if="!questionLocked" class="button primary" :disabled="saving">{{ editingQuestionId ? '保存修改' : '添加题目' }}</button><button v-if="editingQuestionId" type="button" class="button ghost" @click="resetQuestionForm">取消编辑</button><button type="button" class="button ghost" @click="mode = 'levels'">返回关卡</button></div></form>
      <div class="card panel"><h2>已有题目</h2><p v-if="message" class="success" role="status">{{ message }}</p><p v-if="errorMessage" class="notice" role="alert">{{ errorMessage }}</p><ol class="question-list"><li v-for="item in questions" :key="item.id"><div><strong>{{ item.prompt }}</strong><small>{{ typeText(item.question_type) }} · {{ item.points }} 分<template v-if="item.datasets?.length"> · {{ item.datasets.length }} 个数据集</template> · 标准答案：{{ questionAnswerText(item) }}</small></div><div class="actions"><button v-if="!questionLocked" class="button ghost compact" :disabled="saving" @click="editQuestion(item)">编辑</button><button class="button danger compact" :disabled="saving" @click="deleteQuestion(item)">移除题目</button></div></li><li v-if="!questions.length" class="muted">暂无题目。</li></ol></div>
    </section>

    <section v-if="isManager && mode === 'progress' && selected" class="card panel">
      <div class="section-heading">
        <div><h2>{{ selected.title }} · 全班闯关进度</h2><p class="muted">包含未开始学生，便于课堂跟进。</p></div>
        <div class="actions">
          <button v-if="progressPublication" class="button ghost" :disabled="exporting" @click="exportClass(selected, progressPublication.learning_class_id)">导出全班数据</button>
          <button class="button ghost" @click="mode = 'list'; selected = null">返回</button>
        </div>
      </div>
      <div class="form-field progress-class"><label for="challenge-progress-class">班级</label>
        <select id="challenge-progress-class" v-model.number="progressPublicationId" @change="loadProgress">
          <option v-for="item in selectedPublications" :key="item.id" :value="item.id">{{ item.learning_class_name }}</option>
        </select>
      </div>
      <div class="table-wrap"><table class="data-table">
        <thead><tr><th>学生</th><th>关卡</th><th>尝试</th><th>星星</th><th>积分</th><th>状态</th></tr></thead>
        <tbody><tr v-for="row in progressRows" :key="row.student_id">
          <td>{{ row.student_name }}<br /><small>{{ row.student_number }}</small></td><td>{{ row.completed_levels }}/{{ row.total_levels }}</td>
            <td><button v-if="row.attempts && progressPublication" class="button ghost compact" @click="openHistory(selected, String(progressPublication.learning_class_id), row.student_number || row.student_name)">{{ row.attempts }} 次 · 查看最佳</button><span v-else>0</span></td>
          <td>★ {{ row.stars }}</td><td>{{ row.points }}</td><td>{{ row.status }}</td>
        </tr></tbody>
      </table></div>
    </section>

    <section v-if="isManager && mode === 'history' && selected" class="card panel">
      <div class="section-heading">
        <div><h2>{{ selected.title }} · 闯关记录</h2><p class="muted">每名学生在每个班级、每个关卡显示得分率最高的一次，同分取最近一次。</p></div>
        <div class="actions">
          <button class="button primary" :disabled="exporting || loadingHistory || historyFiltersDirty" :title="historyFiltersDirty ? '请先应用筛选' : ''" @click="exportBestResults">{{ exporting ? '导出中…' : '导出最佳成绩 Excel' }}</button>
          <button class="button ghost" :disabled="loadingHistory || exporting" @click="mode = 'list'; selected = null">返回任务</button>
        </div>
      </div>
      <div v-if="historyDetail">
        <div class="section-heading">
          <div><h3>{{ historyDetail.student_name }} · {{ historyDetail.level_title }}</h3><p class="muted">{{ historyDetail.class_name }} · 最佳为第 {{ historyDetail.attempt_number }} 次 · {{ historyDetail.score }}/{{ historyDetail.total_score }} 分</p></div>
          <button class="button ghost" @click="historyDetail = null">返回记录列表</button>
        </div>
        <ol v-if="historyDetail.result_details.length" class="challenge-results">
          <li v-for="detail in historyDetail.result_details" :key="detail.question_id" :class="detail.correct ? 'correct-result' : 'wrong-result'">
            <header><strong>{{ detail.correct ? '正确' : '未完全通过' }} · {{ detail.prompt }}</strong><span>{{ detail.awarded }}/{{ detail.points }} 分</span></header>
            <pre class="history-answer">{{ displayAnswer(detail.answer ?? historyDetail.answers[detail.question_id] ?? '') }}</pre>
            <p v-if="detail.question_type === 'programming'">测试通过 {{ detail.passed_tests ?? 0 }}/{{ detail.total_tests ?? 0 }}</p>
            <p v-else-if="detail.correct_answer" class="answer-line"><b>参考答案</b><span>{{ displayAnswer(detail.correct_answer) }}</span></p>
            <div v-if="detail.test_results?.length" class="challenge-test-results">
              <article v-for="test in detail.test_results" :key="test.index" :class="test.passed ? 'test-pass' : 'test-fail'">
                <strong>用例 {{ test.index }} · {{ test.passed ? '通过' : '未通过' }}{{ test.hidden ? '（隐藏）' : '' }}</strong>
                <template v-if="!test.hidden"><small>输入 {{ test.input || '空' }}</small><small>期望输出 {{ test.expected_output || '运行无报错且有非空输出' }}</small><small>实际输出 {{ test.actual_output || '空' }}</small><small v-if="!test.passed && !test.error && !test.expected_output" class="wrong">未产生标准输出，请使用 print 输出结果</small><small v-if="test.error">{{ test.error }}</small></template>
              </article>
            </div>
            <p v-if="detail.explanation" class="explanation"><b>解析</b><span>{{ detail.explanation }}</span></p>
          </li>
        </ol>
        <template v-else>
          <p class="muted">该次提交没有保存逐题判分明细。</p>
          <div v-for="(answer, questionId) in historyDetail.answers" :key="questionId"><small>题目编号 {{ questionId }}</small><pre class="history-answer">{{ displayAnswer(answer) }}</pre></div>
        </template>
      </div>
      <template v-else>
        <form class="history-filters" @submit.prevent="filterHistory">
          <div class="form-field"><label for="challenge-history-class">班级</label>
            <select id="challenge-history-class" v-model="historyFilters.class_id">
              <option value="">全部班级</option>
              <option v-for="item in selectedPublications" :key="item.id" :value="String(item.learning_class_id)">{{ item.learning_class_name }}</option>
              <option value="0">待核对班级</option>
            </select>
          </div>
          <div class="form-field"><label for="challenge-history-student">学生</label><input id="challenge-history-student" v-model="historyFilters.student" placeholder="姓名或学号" maxlength="150" /></div>
          <div class="form-field"><label for="challenge-history-level">关卡序号</label><input id="challenge-history-level" v-model="historyFilters.level" inputmode="numeric" pattern="[1-9][0-9]*" placeholder="全部关卡" /></div>
          <button class="button primary" :disabled="loadingHistory || exporting">筛选</button>
        </form>
        <p v-if="loadingHistory" role="status" class="muted">正在加载记录…</p>
        <div v-if="history" class="table-wrap">
          <table class="data-table">
            <thead><tr><th>提交时间</th><th>班级</th><th>学生</th><th>关卡</th><th>最佳尝试</th><th>最佳得分</th><th>结果</th><th>详情</th></tr></thead>
            <tbody>
              <tr v-for="item in history.items" :key="item.id">
                <td>{{ recordDateFormat.format(new Date(item.submitted_at)) }}</td><td>{{ item.class_name }}</td>
                <td>{{ item.student_name }}<br /><small>{{ item.student_number }}</small></td>
                <td>第 {{ item.level_order }} 关 · {{ item.level_title }}</td><td>第 {{ item.attempt_number }} 次</td>
                <td>{{ item.score }} / {{ item.total_score }}</td>
                <td>{{ item.percentage }}% · {{ item.passed ? '通关' : '未通关' }}</td>
                <td><button class="button ghost compact" :disabled="loadingHistory" @click="viewAttempt(item.id)">查看最佳作答</button></td>
              </tr>
              <tr v-if="!history.items.length"><td colspan="8" class="muted">没有符合条件的闯关记录。</td></tr>
            </tbody>
          </table>
          <div v-if="history.pages > 1" class="actions list-pagination" aria-label="闯关记录分页">
            <button class="button ghost compact" :disabled="loadingHistory || history.page <= 1" @click="loadHistory(history.page - 1)">上一页</button>
            <span>第 {{ history.page }} / {{ history.pages }} 页 · 共 {{ history.count }} 条</span>
            <button class="button ghost compact" :disabled="loadingHistory || history.page >= history.pages" @click="loadHistory(history.page + 1)">下一页</button>
          </div>
        </div>
      </template>
    </section>

    <section v-if="!isManager && mode === 'levels' && selected" class="challenge-map"><div class="section-heading"><div><h2>{{ selected.title }}</h2><p class="muted">{{ selected.catalog_path?.display_name || '待补充三级知识点' }}</p><p class="muted">{{ selected.story }}</p></div><button class="button ghost" @click="mode = 'list'; selected = null">返回主题</button></div><div class="reward-strip"><span>已通关 <strong>{{ selected.my_completed_levels }}/{{ selected.level_count }}</strong></span><span>星星 <strong>★ {{ selected.my_stars || 0 }}</strong></span><span>积分 <strong>{{ selected.my_points || 0 }}</strong></span></div><article v-for="level in levels" :key="level.id" class="level-card card" :class="{ locked: !level.unlocked && !level.passed, cleared: level.passed }"><span class="level-no">{{ level.order }}</span><div><small>第 {{ level.order }} 关</small><h3>{{ level.title }}</h3><p>{{ level.story }}</p><span v-if="level.passed" class="stars">{{ '★'.repeat(level.best_stars) }}{{ '☆'.repeat(3-level.best_stars) }}</span><small v-else>{{ level.question_count }} 题 · 通关线 {{ level.pass_score }}% · 不限次数</small></div><button class="button primary" :disabled="!level.unlocked" @click="playLevel(level)">{{ !level.unlocked ? '未解锁' : hasPendingGrade(selected.id, level.id) ? '查看判分进度' : level.passed ? '再次挑战' : '开始挑战' }}</button></article></section>

    <section v-if="!isManager && mode === 'play' && selected && selectedLevel" class="card panel answer-panel">
      <div class="section-heading"><div><p class="eyebrow">LEVEL {{ selectedLevel.order }}</p><h2>{{ selectedLevel.title }}</h2></div><button class="button ghost" :disabled="saving || runningQuestion !== null" @click="mode = 'levels'">返回地图</button></div>
      <article v-for="(question,index) in questions" :key="question.id" class="answer-question" :inert="saving">
        <h3>{{ index + 1 }}. {{ question.prompt }} <small>{{ question.points }} 分</small></h3>
        <template v-if="['single_choice','true_false'].includes(question.question_type)"><label v-for="option in question.options" :key="`radio-${option}`" class="option"><input v-model="answers[String(question.id)]" type="radio" :name="`challenge-${question.id}`" :value="option" :disabled="!!result" />{{ option }}</label></template>
        <template v-else-if="question.question_type === 'multiple_choice'"><label v-for="option in question.options" :key="`check-${option}`" class="option"><input v-model="answers[String(question.id)]" type="checkbox" :value="option" :disabled="!!result" />{{ option }}</label></template>
        <div v-else-if="question.question_type === 'programming'" class="code-workspace">
          <StudentDatasetBar :datasets="question.datasets ?? []"
            :load-details="() => loadStudentDatasets(question.id)" />
          <div v-if="!result" class="code-toolbar">
            <label class="code-note">试运行环境
                <select v-model="serverTrial" :disabled="saving || runningQuestion !== null" @change="codeOutputs = {}">
                  <option :value="false">浏览器 · Python / NumPy / Pandas</option>
                  <option :value="true">服务器 · 分词 / NLTK / PyTorch</option>
                </select>
              </label>
            <div class="actions">
              <small v-if="draftStatus[question.id]" class="draft-note">{{ draftStatus[question.id] }}</small>
              <button v-if="!result && question.starter_code" type="button" class="button ghost compact" :disabled="saving || runningQuestion === question.id" @click="resetStarterCode(question)">恢复初始模板</button>
            </div>
          </div>
          <StudentCodeHistory v-if="selectedLevel" :question-id="question.id" :attempts="levelAttempts(selectedLevel.id)"
            :disabled="!!result || saving || runningQuestion === question.id"
            @load-code="setStringAnswer(question.id, $event)" />
          <PythonCodeEditor :model-value="stringAnswer(question.id)" min-height="240px" :error-line="diagnostic(question.id)?.error_line" :error-text="diagnostic(question.id)?.stderr" :disabled="!!result || saving || runningQuestion === question.id" placeholder="# 在此编写 Python 代码，按 Ctrl+Enter 可快速试运行&#10;text = input().strip()&#10;print(text)" :aria-label="`第 ${index + 1} 题 Python 代码`" @update:model-value="setStringAnswer(question.id, $event)" @run="runCode(question.id)" />
          <template v-if="!result">
            <label :for="`challenge-input-${question.id}`">试运行输入（可选）</label>
            <textarea :id="`challenge-input-${question.id}`" v-model="codeInputs[question.id]" @input="delete codeOutputs[question.id]" class="text-answer code-input" rows="2" maxlength="10000" :disabled="saving || runningQuestion === question.id" placeholder="模拟标准输入（input() 读取的内容），留空表示无输入" spellcheck="false" />
            <div class="actions">
              <button type="button" class="button ghost" :disabled="saving || runningQuestion !== null || !stringAnswer(question.id).trim()" @click="runCode(question.id)">{{ runningQuestion === question.id ? '运行中…' : '运行代码 (Ctrl+Enter)' }}</button>
              <button v-if="runningQuestion === question.id && !serverTrial" type="button" class="button ghost compact" @click="stopPreview">停止</button>
              <small role="status">{{ runningQuestion === question.id ? trialStatus : '试运行不计分，正式提交以服务器结果为准。' }}</small>
            </div>
            <div v-if="codeOutputs[question.id]" class="code-output" aria-live="polite">
              <strong>运行输出</strong>
              <pre>{{ codeOutputs[question.id]?.stdout || '无输出' }}</pre>
            </div>
          </template>
        </div>
        <PythonCodeEditor v-else-if="question.answer_format === 'code'" :model-value="stringAnswer(question.id)" min-height="180px" :disabled="!!result" placeholder="请按标准代码格式填写，空格、缩进和换行均参与判分" :aria-label="`第 ${index + 1} 题代码作答`" @update:model-value="setStringAnswer(question.id, $event)" />
        <textarea v-else v-model="answers[String(question.id)]" class="text-answer" :disabled="!!result" placeholder="请输入答案" spellcheck="false" />
      </article>
      <button v-if="!result" class="button primary" aria-live="polite" :disabled="saving || runningQuestion !== null || !questions.length" @click="submitChallenge">{{ queueStatus || (saving ? '判分中…' : '提交挑战') }}</button>
      <div v-else class="result-card" :class="{ failed: !result.passed }">
        <strong>{{ result.percentage }}%</strong>
        <h3>{{ result.passed ? `通关成功 · ${'★'.repeat(result.stars)}` : '尚未通关' }}</h3>
        <p>本次成绩对应 {{ result.points_earned }} 积分；累计星级和积分按各关最佳成绩统计。每道题的判分、答案和解析如下：</p>
        <ol class="challenge-results">
          <li v-for="item in result.result_details" :key="item.question_id" :class="item.correct ? 'correct-result' : 'wrong-result'">
            <header><strong>{{ item.correct ? '正确' : '错误' }} · {{ item.prompt }}</strong><span>得分 {{ item.awarded }}/{{ item.points }}</span></header>
            <template v-if="item.question_type !== 'programming'">
              <p class="answer-line"><b>你的答案</b><span>{{ displayAnswer(item.answer) }}</span></p>
              <p class="answer-line"><b>参考答案</b><span>{{ displayAnswer(item.correct_answer) }}</span></p>
            </template>
            <template v-else>
              <p class="programming-summary">测试通过 {{ item.passed_tests ?? 0 }}/{{ item.total_tests ?? 0 }}</p>
              <div v-if="item.test_results?.length" class="challenge-test-results">
                <article v-for="test in item.test_results" :key="test.index" :class="test.passed ? 'test-pass' : 'test-fail'">
                  <strong>用例 {{ test.index }} · {{ test.passed ? '通过' : '未通过' }}{{ test.hidden ? '（隐藏）' : '' }}</strong>
                  <template v-if="!test.hidden"><small>输入：{{ test.input || '空' }}</small><small>期望：{{ test.expected_output || '运行无报错且有非空输出' }}</small><small>实际：{{ test.actual_output || '空' }}</small><small v-if="!test.passed && !test.error && !test.expected_output" class="wrong">未产生标准输出，请使用 print 输出结果</small><small v-if="test.error">错误：{{ test.error }}</small></template>
                </article>
              </div>
            </template>
            <p class="explanation"><b>解析</b><span>{{ item.explanation || '暂无解析' }}</span></p>
          </li>
        </ol>
        <button v-if="selectedLevel" class="button primary" @click="playLevel(selectedLevel)">再次挑战（不限次数）</button> <button class="button ghost" @click="mode = 'levels'; selectedLevel = null">返回地图</button>
      </div>
    </section>

    <section v-if="mode === 'list'" class="card panel table-wrap">
      <h2 v-if="showArchived">已移除任务</h2>
      <p v-if="loading" class="muted">正在加载闯关活动…</p>
      <table v-else class="data-table">
        <thead><tr><th>闯关主题</th><th>课程 / 班级</th><th>关卡与奖励</th><th>状态</th><th>操作</th></tr></thead>
        <tbody>
          <tr v-for="item in campaigns" :key="item.id">
            <td><strong>{{ item.title }}</strong><br /><small :class="{ 'missing-link': !item.catalog_path }">{{ item.catalog_path?.display_name || '待补充三级知识点' }}</small><br /><small v-if="item.story">{{ item.story }}</small></td>
            <td>{{ item.course_name }}<br /><small>{{ isManager ? item.publications?.map((publication) => publication.learning_class_name).join('、') : item.learning_class_name }}</small></td>
            <td>{{ item.level_count }} 关<br /><small>二星 {{ item.two_star_score }}% · 三星 {{ item.three_star_score }}%</small></td>
            <td>
              <span v-if="isManager && item.archived_at" class="status off">已移除</span>
              <span v-else-if="isManager" class="status">{{ item.publications?.filter((publication) => publication.status === 'published').length ?? 0 }} 个班开放</span>
              <template v-else><span class="status" :class="{ off: item.status !== 'published' }">{{ item.status === 'published' ? '进行中' : '已关闭' }}</span><br /><small>{{ item.my_completed_levels }}/{{ item.level_count }} 关 · ★ {{ item.my_stars || 0 }}</small></template>
            </td>
            <td><div class="actions">
              <template v-if="isManager">
                <template v-if="!item.archived_at">
                  <button class="button ghost compact" @click="manageLevels(item)">关卡</button>
                  <button class="button ghost compact" @click="editCampaign(item)">编辑</button>
                  <button v-if="item.level_count" class="button ghost compact" @click="openPublishCampaign(item)">发布班级</button>
                  <button class="button ghost compact" @click="showProgress(item)">全班进度</button>
                </template>
                <button class="button primary compact" @click="openHistory(item)">闯关记录</button>
                <button v-if="item.archived_at" class="button ghost compact" :disabled="saving" @click="restoreCampaign(item)">恢复任务</button>
                <button v-else class="button danger compact" :disabled="saving" @click="deleteCampaign(item)">移除任务</button>
              </template>
              <button v-else class="button primary compact" @click="openStudentCampaign(item)">进入地图</button>
            </div></td>
          </tr>
          <tr v-if="!campaigns.length"><td colspan="5" class="muted">{{ showArchived ? '暂无已移除的任务。' : '暂无可访问的闯关活动。' }}</td></tr>
        </tbody>
      </table>
      <div v-if="campaignPages > 1" class="actions list-pagination" aria-label="闯关任务分页">
        <button class="button ghost compact" :disabled="loading || campaignPage <= 1" @click="load(campaignPage - 1)">上一页</button>
        <span>第 {{ campaignPage }} / {{ campaignPages }} 页</span>
        <button class="button ghost compact" :disabled="loading || campaignPage >= campaignPages" @click="load(campaignPage + 1)">下一页</button>
      </div>
    </section>
  </AppShell>
</template>

<style scoped>
.history-filters { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)) auto; align-items: end; gap: 12px; margin-bottom: 16px; }
.progress-class { max-width: 280px; margin: 0 0 16px; }
.history-answer { max-height: 280px; overflow: auto; padding: 12px; border-radius: 8px; background: #f2f5f9; white-space: pre-wrap; overflow-wrap: anywhere; }
.list-pagination { margin-top: 16px; align-items: center; justify-content: flex-end; }
.publication-list { margin: 0; padding: 0; list-style: none; }
.publication-list li { display: flex; align-items: center; gap: 12px; padding: 8px 0; }
.publication-list li strong { flex: 1; }
@media (max-width: 700px) { .history-filters { grid-template-columns: 1fr; } }
.code-workspace { display: grid; gap: 8px; }
.code-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.code-note { padding: 6px 10px; border-radius: 8px; background: #eef3f9; color: #41566c; font-size: 12px; font-weight: 700; }
.code-input { min-height: 0; font-family: monospace; }
.code-output { padding: 12px; border-radius: 10px; background: #f2f5f9; }
.code-output pre { max-height: 230px; overflow: auto; margin: 6px 0; white-space: pre-wrap; overflow-wrap: anywhere; }
.page-heading,.section-heading{display:flex;align-items:end;justify-content:space-between;gap:20px;margin-bottom:26px}.section-heading{align-items:start}.section-heading h2{margin:0 0 6px}.compact{min-height:32px;padding:6px 10px;font-size:12px}small{color:#718096}.missing-link{color:#a36213;font-weight:700}.split-layout{display:grid;grid-template-columns:1.05fr .95fr;gap:22px}.split-layout h2{margin:0}.level-list,.question-list{list-style:none;margin:0;padding:0}.level-list li,.question-list li{display:flex;align-items:center;gap:12px;padding:14px 0;border-bottom:1px solid #edf0f5}.level-list li>div:nth-child(2),.question-list li>div{min-width:0;flex:1;display:grid;gap:5px}.level-no{display:grid;place-items:center;flex:0 0 auto;width:38px;height:38px;border-radius:12px;color:#fff;background:linear-gradient(135deg,#7b61ff,#5269db);font-weight:900}.inline-check{display:flex;align-items:center;gap:8px;margin-top:9px}.inline-check input{width:auto}.starter-danger{margin:8px 0;padding:9px 12px;border-radius:9px;background:#fff0f2;color:#a3263d;font-size:12px;font-weight:700}.strict-code-editor,.text-answer.code{min-height:180px;color:#e7eef7!important;background:#172233!important;font-family:ui-monospace,SFMono-Regular,Consolas,monospace!important;line-height:1.55;tab-size:4;white-space:pre}.test-heading{display:flex;justify-content:space-between;align-items:center}.test-case{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:10px;padding:12px;border:1px solid #e1e6ef;border-radius:12px}.test-case textarea{min-height:76px;font-family:monospace}.reward-strip{display:flex;gap:12px;margin-bottom:22px}.reward-strip span{padding:12px 16px;border:1px solid #e2e7f4;border-radius:12px;background:#fff;color:#65738a}.reward-strip strong{color:#5269db}.level-card{display:grid;grid-template-columns:auto 1fr auto;align-items:center;gap:18px;margin:12px 0;padding:20px}.level-card h3{margin:4px 0 7px}.level-card p{margin:0 0 7px;color:#67758b}.level-card.locked{opacity:.58}.level-card.cleared{border-color:#ccebdd;background:#f8fffc}.stars{color:#f5a623;font-size:20px;letter-spacing:2px}.answer-panel{max-width:920px;margin:auto}.answer-question{padding:18px 0;border-bottom:1px solid #edf0f5}.option{display:flex;align-items:center;gap:10px;padding:10px 12px;margin:7px 0;border:1px solid #dce3ee;border-radius:10px}.option input{width:auto}.text-answer{width:100%;min-height:90px;padding:12px;border:1px solid #dce3ee;border-radius:10px}.result-card{margin-top:22px;padding:22px;border-radius:16px;background:#eaf9f2;color:#176b55}.result-card.failed{background:#fff3f5;color:#963b4d}.result-card>strong{font-size:38px}.challenge-results{display:grid;gap:12px;margin:18px 0;padding:0;list-style:none}.challenge-results>li{padding:16px;border:1px solid #dce8e3;border-radius:12px;background:#fff;color:#243447}.challenge-results>li.wrong-result{border-color:#f0cbd2;background:#fffafb}.challenge-results header{display:flex;align-items:start;justify-content:space-between;gap:14px}.challenge-results header>strong{color:#176b55}.challenge-results .wrong-result header>strong{color:#a33a4d}.challenge-results header>span{flex:0 0 auto;color:#68758a;font-size:11px;font-weight:800}.answer-line{display:grid;grid-template-columns:74px minmax(0,1fr);gap:10px;margin:10px 0!important}.answer-line b,.explanation b{color:#68758a;font-size:11px}.answer-line span,.explanation span{white-space:pre-wrap;overflow-wrap:anywhere}.programming-summary{font-weight:800}.challenge-test-results{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin:10px 0}.challenge-test-results article{padding:10px;border-radius:9px}.challenge-test-results article>strong,.challenge-test-results article>small{display:block;margin:3px 0;white-space:pre-wrap;overflow-wrap:anywhere}.test-pass{background:#e8f7ee}.test-fail{background:#fff0ec}.explanation{display:grid;grid-template-columns:74px minmax(0,1fr);gap:10px;margin:12px 0 0!important;padding-top:12px;border-top:1px solid #edf0f5}.correct{color:#176b55}.wrong{color:#a33a4d}@media(max-width:900px){.split-layout{grid-template-columns:1fr}}@media(max-width:680px){.page-heading,.section-heading{align-items:stretch;flex-direction:column}.level-card{grid-template-columns:auto 1fr}.level-card button{grid-column:1/-1}.reward-strip{display:grid;grid-template-columns:repeat(3,1fr)}.reward-strip span{padding:9px;font-size:11px}.test-case,.challenge-test-results{grid-template-columns:1fr}.challenge-results header{display:grid}.answer-line,.explanation{grid-template-columns:1fr}}
</style>
