<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import AppShell from '../components/AppShell.vue'
import { ApiError } from '../api/client'
import {
  evaluationApi,
  type CycleSubmission,
  type EvaluationCycle,
  type EvaluationDashboard,
  type EvaluationDashboardRow,
  type EvaluationResult,
  type EvaluationResultVersionItem,
  type TeacherBatchPlan,
} from '../api/evaluation'
import { learningApi, type Course } from '../api/learning'
import { studentLocale } from '../i18n/studentLocale'
import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()
const isManager = computed(() => auth.user?.role === 'admin' || auth.user?.role === 'teacher')
const loading = ref(true)
const saving = ref(false)
const errorMessage = ref('')
const message = ref('')
const cycles = ref<EvaluationCycle[]>([])
const courses = ref<Course[]>([])
const selectedCycleId = ref(0)
const dashboard = ref<EvaluationDashboard | null>(null)
const submissions = ref<CycleSubmission[]>([])
const results = ref<EvaluationResult[]>([])
const publishSelection = ref<number[]>([])
const batchSelection = ref<number[]>([])
const showCycleForm = ref(false)
const editingCycleId = ref<number | null>(null)
const showBatchForm = ref(false)
const batchOverwrite = ref(false)
const batchPreview = ref<TeacherBatchPlan | null>(null)
const batchScores = reactive<Record<number, string>>({})
const batchComments = reactive<Record<number, string>>({})
const batchOverallComment = ref('')
const teacherTarget = ref<EvaluationDashboardRow | null>(null)
const teacherForm = ref<HTMLFormElement | null>(null)
const openingTeacher = ref(false)
const showBatchComments = ref(false)
const showTeacherComments = ref(false)
const evaluationMode = ref<'teacher' | 'ai'>('teacher')
const teacherScores = reactive<Record<number, string>>({})
const teacherComments = reactive<Record<number, string>>({})
const teacherOverallComment = ref('')
const aiAdjustReason = ref('')
const aiCurrentSubmission = ref<CycleSubmission | null>(null)
const peerInspectTarget = ref<EvaluationDashboardRow | null>(null)
const peerInspectList = ref<CycleSubmission[]>([])
const loadingPeerInspect = ref(false)
const showVersionsPanel = ref(false)
const versionsTitle = ref('')
const versionItems = ref<EvaluationResultVersionItem[]>([])
const loadingVersions = ref(false)
const studentNumber = ref('')

const METRIC_OPTIONS: Array<{ key: string; label: string }> = [
  { key: 'preview_progress', label: '预习进度' },
  { key: 'preview_completion', label: '预习完成率' },
  { key: 'homework_completion', label: '作业提交率' },
  { key: 'homework_score', label: '作业得分' },
  { key: 'practice_participation', label: '练习参与率' },
  { key: 'practice_score', label: '练习得分' },
  { key: 'challenge_score', label: '闯关得分（最佳记录）' },
  { key: 'progress', label: '练习进步度' },
  { key: 'attendance_rate', label: '出勤率' },
]
const METRIC_LABELS: Record<string, string> = Object.fromEntries(
  METRIC_OPTIONS.map((item) => [item.key, item.label]),
)
const DEFAULT_METRIC_BINDINGS: Record<string, string[]> = {
  学习态度: ['preview_progress', 'attendance_rate', 'homework_completion'],
  知识掌握: ['homework_score', 'practice_score'],
  任务完成: ['preview_completion', 'homework_completion', 'practice_participation'],
  课堂参与: ['attendance_rate', 'practice_participation'],
  进步情况: ['progress'],
}

function localizedDate(value: string) {
  return new Date(value).toLocaleString(studentLocale.value, { hour12: false })
}

function sourceContribution(score: string | null, weight: string | number | undefined) {
  if (score === null || score === undefined || weight === undefined) return '—'
  const value = Number(score) * Number(weight) / 100
  if (!Number.isFinite(value)) return '—'
  return value.toFixed(2)
}
const peerTarget = ref<null | {
  student_id: number
  student_number: string
  student_name: string
  already_evaluated: boolean
}>(null)
const peerScores = reactive<Record<number, string>>({})
const peerComments = reactive<Record<number, string>>({})
const peerOverallComment = ref('')
const reviewReasons = reactive<Record<number, string>>({})

const defaultDimensions = () => [
  { name: '学习态度', description: '学习投入、出勤和主动完成情况', weight: '20.00', max_score: '100.00', is_active: true, metrics: [...DEFAULT_METRIC_BINDINGS.学习态度] },
  { name: '知识掌握', description: '作业与练习反映出的知识理解程度', weight: '25.00', max_score: '100.00', is_active: true, metrics: [...DEFAULT_METRIC_BINDINGS.知识掌握] },
  { name: '任务完成', description: '预习、作业和练习的完成情况', weight: '25.00', max_score: '100.00', is_active: true, metrics: [...DEFAULT_METRIC_BINDINGS.任务完成] },
  { name: '课堂参与', description: '课堂出勤、练习参与和学习互动情况', weight: '15.00', max_score: '100.00', is_active: true, metrics: [...DEFAULT_METRIC_BINDINGS.课堂参与] },
  { name: '进步情况', description: '本周期内学习表现的变化趋势', weight: '15.00', max_score: '100.00', is_active: true, metrics: [...DEFAULT_METRIC_BINDINGS.进步情况] },
]

function localInputDate(offsetDays = 0) {
  const date = new Date(Date.now() + offsetDays * 86400000)
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}

function isoToLocalInput(iso: string) {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return localInputDate()
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}

const cycleForm = reactive({
  course_id: 0,
  learning_class_id: 0,
  title: '',
  starts_at: localInputDate(),
  ends_at: localInputDate(14),
  required_peer_count: 3,
  teacher_weight: '40.00',
  peer_weight: '30.00',
  ai_weight: '30.00',
  practice_score_policy: 'best' as 'best' | 'latest',
  practice_daily_cap: 0,
  attendance_late_weight: '1.00',
  partial_credit_enabled: false,
  dimensions: defaultDimensions(),
})

const selectedCycle = computed(() => cycles.value.find((item) => item.id === selectedCycleId.value) ?? null)
const teacherCycleEditable = computed(() => selectedCycle.value !== null
  && !['published', 'archived'].includes(selectedCycle.value.status))
const teacherDimensions = computed(() => selectedCycle.value?.dimensions.filter((item) => item.is_active) ?? [])
const pendingTeachers = computed(() => dashboard.value?.students.filter((item) => !item.teacher_done && !item.is_published) ?? [])
const nextTeacher = computed(() => pendingTeachers.value.find((item) => item.student_id !== teacherTarget.value?.student_id))
const selectedCourse = computed(() => courses.value.find((item) => item.id === cycleForm.course_id))
const peerCompleted = computed(() => new Set(
  submissions.value.filter((item) => item.source === 'peer').map((item) => item.student_id),
).size)
const currentResults = computed(() => selectedCycleId.value
  ? results.value.filter((item) => item.cycle_id === selectedCycleId.value)
  : results.value)

function errorText(error: unknown) {
  if (!(error instanceof ApiError)) return '操作失败，请稍后重试'
  const detail = Object.values(error.details)[0]
  return Array.isArray(detail) ? String(detail[0]) : error.message
}

function clearNotices() {
  errorMessage.value = ''
  message.value = ''
}

function courseChanged() {
  cycleForm.learning_class_id = selectedCourse.value?.classes[0]?.id ?? 0
}

function addDimension() {
  cycleForm.dimensions.push({
    name: '', description: '', weight: '0.00', max_score: '100.00', is_active: true, metrics: [],
  })
}

function toggleDimensionMetric(dimensionIndex: number, metricKey: string) {
  const dim = cycleForm.dimensions[dimensionIndex]
  if (!dim) return
  const exists = dim.metrics.includes(metricKey)
  dim.metrics = exists
    ? dim.metrics.filter((item) => item !== metricKey)
    : [...dim.metrics, metricKey]
}

function openCreateCycleForm() {
  editingCycleId.value = null
  cycleForm.course_id = courses.value[0]?.id ?? 0
  courseChanged()
  cycleForm.title = ''
  cycleForm.starts_at = localInputDate()
  cycleForm.ends_at = localInputDate(14)
  cycleForm.required_peer_count = 3
  cycleForm.teacher_weight = '40.00'
  cycleForm.peer_weight = '30.00'
  cycleForm.ai_weight = '30.00'
  cycleForm.practice_score_policy = 'best'
  cycleForm.practice_daily_cap = 0
  cycleForm.attendance_late_weight = '1.00'
  cycleForm.partial_credit_enabled = false
  cycleForm.dimensions = defaultDimensions()
  showCycleForm.value = true
}

function openEditCycleForm() {
  if (!selectedCycle.value || selectedCycle.value.status !== 'draft') return
  const c = selectedCycle.value
  editingCycleId.value = c.id
  cycleForm.course_id = c.course_id
  cycleForm.learning_class_id = c.learning_class_id
  cycleForm.title = c.title
  cycleForm.starts_at = isoToLocalInput(c.starts_at)
  cycleForm.ends_at = isoToLocalInput(c.ends_at)
  cycleForm.required_peer_count = c.required_peer_count
  cycleForm.teacher_weight = c.teacher_weight
  cycleForm.peer_weight = c.peer_weight
  cycleForm.ai_weight = c.ai_weight
  cycleForm.practice_score_policy = c.practice_score_policy
  cycleForm.practice_daily_cap = c.practice_daily_cap
  cycleForm.attendance_late_weight = c.attendance_late_weight
  cycleForm.partial_credit_enabled = Boolean(c.partial_credit_enabled)
  cycleForm.dimensions = c.dimensions.map((dim) => ({
    name: dim.name,
    description: dim.description,
    weight: dim.weight,
    max_score: dim.max_score,
    is_active: dim.is_active,
    metrics: Object.keys(dim.metric_binding || {}),
  }))
  showCycleForm.value = true
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

function removeDimension(index: number) {
  if (cycleForm.dimensions.length > 1) cycleForm.dimensions.splice(index, 1)
}

async function loadCycles() {
  cycles.value = (await evaluationApi.cycles()).items
  if (!selectedCycleId.value || !cycles.value.some((item) => item.id === selectedCycleId.value)) {
    const preferred = isManager.value
      ? cycles.value[0]
      : cycles.value.find((item) => item.status === 'open') ?? cycles.value[0]
    selectedCycleId.value = preferred?.id ?? 0
  }
}

async function loadCycleData() {
  const cycleId = selectedCycleId.value
  dashboard.value = null
  submissions.value = []
  if (!cycleId) return
  if (isManager.value) {
    const [dashboardData, submissionData] = await Promise.all([
      evaluationApi.dashboard(cycleId),
      evaluationApi.submissions(cycleId),
    ])
    if (selectedCycleId.value !== cycleId) return
    dashboard.value = dashboardData
    submissions.value = submissionData.items
    publishSelection.value = dashboardData.students
      .filter((item) => item.can_publish && !item.is_published)
      .map((item) => item.student_id)
    batchSelection.value = batchSelection.value.filter((studentId) =>
      dashboardData.students.some((item) => item.student_id === studentId && !item.is_published),
    )
  } else {
    const data = await evaluationApi.submissions(cycleId)
    if (selectedCycleId.value === cycleId) submissions.value = data.items
  }
}

function batchEvaluatePending() {
  batchSelection.value = pendingTeachers.value.map((item) => item.student_id)
  openBatchEvaluation()
}

function fillTeacherScores(scores: Record<number, string>, percent: number) {
  for (const dimension of teacherDimensions.value) {
    const maxInCents = Math.round(Number(dimension.max_score) * 100)
    scores[dimension.id] = (Math.round(maxInCents * percent / 100) / 100).toFixed(2)
  }
}

function openBatchEvaluation() {
  if (saving.value || openingTeacher.value || !teacherCycleEditable.value) return
  if (!batchSelection.value.length) {
    errorMessage.value = '请先勾选需要批量评价的学生'
    return
  }
  teacherTarget.value = null
  teacherDimensions.value.forEach((dimension) => {
    batchScores[dimension.id] = ''
    batchComments[dimension.id] = ''
  })
  batchOverallComment.value = ''
  showBatchComments.value = false
  batchOverwrite.value = false
  batchPreview.value = null
  showBatchForm.value = true
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

function batchPayload(preview: boolean) {
  return {
    student_ids: batchSelection.value,
    scores: teacherDimensions.value.map((dimension) => ({
      dimension_id: dimension.id,
      score: batchScores[dimension.id],
      comment: batchComments[dimension.id] ?? '',
    })),
    overall_comment: batchOverallComment.value.trim(),
    overwrite: batchOverwrite.value,
    preview,
  }
}

async function previewTeacherBatch() {
  if (!selectedCycle.value || saving.value) return
  saving.value = true
  clearNotices()
  try {
    batchPreview.value = await evaluationApi.teacherBatch(
      selectedCycle.value.id, batchPayload(true),
    )
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

async function saveTeacherBatch() {
  if (!selectedCycle.value || saving.value || !batchSelection.value.length
      || (batchOverwrite.value && !batchPreview.value?.eligible)) return
  saving.value = true
  clearNotices()
  try {
    const result = await evaluationApi.teacherBatch(
      selectedCycle.value.id, batchPayload(false),
    )
    message.value = `批量教师评价完成：新增 ${result.created ?? 0} 人，覆盖 ${result.overwritten ?? 0} 人，跳过 ${result.skipped ?? 0} 人。`
    showBatchForm.value = false
    batchPreview.value = null
    batchSelection.value = []
    await refreshAfterSave()
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

function submitTeacherBatch() {
  return batchOverwrite.value ? previewTeacherBatch() : saveTeacherBatch()
}

async function refreshAfterSave() {
  try {
    await loadCycleData()
    return true
  } catch {
    errorMessage.value = '评价已保存，班级进度刷新失败，请刷新页面查看。'
    return false
  }
}

async function initialize() {
  loading.value = true
  try {
    if (isManager.value) {
      const [, courseData] = await Promise.all([loadCycles(), learningApi.courses()])
      courses.value = courseData.items
      cycleForm.course_id = courses.value[0]?.id ?? 0
      courseChanged()
    } else {
      await Promise.all([
        loadCycles(),
        evaluationApi.results().then((data) => { results.value = data.items }),
      ])
    }
    await loadCycleData()
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    loading.value = false
  }
}

async function saveCycle() {
  saving.value = true
  clearNotices()
  const dimensionsPayload = cycleForm.dimensions.map((item) => {
    const metricBinding: Record<string, string> = {}
    item.metrics.forEach((metricKey) => { metricBinding[metricKey] = '1.00' })
    return {
      name: item.name,
      description: item.description,
      weight: item.weight,
      max_score: item.max_score,
      is_active: item.is_active,
      metric_binding: metricBinding,
    }
  })
  const basePayload = {
    title: cycleForm.title,
    starts_at: new Date(cycleForm.starts_at).toISOString(),
    ends_at: new Date(cycleForm.ends_at).toISOString(),
    required_peer_count: cycleForm.required_peer_count,
    teacher_weight: cycleForm.teacher_weight,
    peer_weight: cycleForm.peer_weight,
    ai_weight: cycleForm.ai_weight,
    practice_score_policy: cycleForm.practice_score_policy,
    practice_daily_cap: cycleForm.practice_daily_cap,
    attendance_late_weight: cycleForm.attendance_late_weight,
    partial_credit_enabled: cycleForm.partial_credit_enabled,
    dimensions: dimensionsPayload,
  }
  try {
    if (editingCycleId.value) {
      const updated = await evaluationApi.updateCycle(editingCycleId.value, basePayload)
      const index = cycles.value.findIndex((item) => item.id === updated.id)
      if (index >= 0) cycles.value[index] = updated
      editingCycleId.value = null
      showCycleForm.value = false
      message.value = '草稿评价周期设置已更新。'
      await loadCycleData()
    } else {
      const created = await evaluationApi.createCycle({
        course_id: cycleForm.course_id,
        learning_class_id: cycleForm.learning_class_id,
        ...basePayload,
      })
      cycles.value.unshift(created)
      selectedCycleId.value = created.id
      cycleForm.title = ''
      cycleForm.dimensions = defaultDimensions()
      showCycleForm.value = false
      message.value = '评价周期已创建，可确认设置后开放学生互评。'
    }
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

async function setCycleStatus(status: 'open' | 'review' | 'archived') {
  if (!selectedCycle.value) return
  if (status === 'archived' && !window.confirm(`确认归档“${selectedCycle.value.title}”吗？归档后该周期将只读锁定。`)) return
  saving.value = true
  clearNotices()
  try {
    const updated = await evaluationApi.updateCycle(selectedCycle.value.id, { status })
    const index = cycles.value.findIndex((item) => item.id === updated.id)
    cycles.value[index] = updated
    message.value = status === 'open'
      ? '评价周期已开放'
      : status === 'review'
        ? '已停止互评并进入教师审核'
        : '评价周期已归档'
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

async function openTeacherEvaluation(row: EvaluationDashboardRow) {
  const cycleId = selectedCycleId.value
  if (!teacherCycleEditable.value || openingTeacher.value || row.is_published) return
  let existing = submissions.value.find((item) => item.source === 'teacher' && item.student_id === row.student_id)
  if (row.teacher_done && !existing) {
    openingTeacher.value = true
    try {
      const data = await evaluationApi.submissions(cycleId, { student_id: row.student_id, source: 'teacher' })
      existing = data.items[0]
    } catch (error) {
      errorMessage.value = errorText(error)
      return
    } finally { openingTeacher.value = false }
    if (cycleId !== selectedCycleId.value) return
  }
  showBatchForm.value = false
  evaluationMode.value = 'teacher'
  teacherTarget.value = row
  showTeacherComments.value = false
  teacherDimensions.value.forEach((dimension) => {
    const score = existing?.scores.find((item) => item.dimension_id === dimension.id)
    teacherScores[dimension.id] = score?.score ?? ''
    teacherComments[dimension.id] = score?.comment ?? ''
  })
  teacherOverallComment.value = existing?.overall_comment ?? ''
  await nextTick()
  teacherForm.value?.scrollIntoView({ block: 'start' })
  teacherForm.value?.querySelector<HTMLInputElement>('input[type="number"]')?.focus({ preventScroll: true })
}

async function openAiEvaluation(row: EvaluationDashboardRow) {
  if (saving.value || openingTeacher.value || !selectedCycle.value) return
  const cycleId = selectedCycle.value.id
  let existing = submissions.value.find(
    (item) => item.source === 'ai' && item.student_id === row.student_id,
  )
  if (!existing && row.ai_status !== 'missing') {
    openingTeacher.value = true
    try {
      const data = await evaluationApi.submissions(cycleId, { student_id: row.student_id, source: 'ai' })
      existing = data.items[0]
    } catch (error) {
      errorMessage.value = errorText(error)
      return
    } finally {
      openingTeacher.value = false
    }
    if (cycleId !== selectedCycleId.value) return
  }
  showBatchForm.value = false
  peerInspectTarget.value = null
  evaluationMode.value = 'ai'
  teacherTarget.value = row
  aiCurrentSubmission.value = existing ?? null
  selectedCycle.value?.dimensions.forEach((dimension) => {
    const score = existing?.scores.find((item) => item.dimension_id === dimension.id)
    teacherScores[dimension.id] = score?.score ?? ''
    teacherComments[dimension.id] = score?.comment ?? ''
  })
  teacherOverallComment.value = existing?.overall_comment ?? ''
  aiAdjustReason.value = ''
  await nextTick()
  teacherForm.value?.scrollIntoView({ block: 'start' })
}

const aiEvidenceView = computed(() => {
  const ev = (aiCurrentSubmission.value?.evidence ?? {}) as Record<string, unknown>
  const metricsRaw = (ev.metrics ?? {}) as Record<string, string>
  const metrics = Object.entries(metricsRaw).map(([key, value]) => ({
    key,
    label: METRIC_LABELS[key] || key,
    value,
  }))
  const covered = Array.isArray(ev.modules_covered) ? (ev.modules_covered as string[]) : []
  const missing = Array.isArray(ev.modules_missing) ? (ev.modules_missing as string[]) : []
  const adjustments = Array.isArray(ev.teacher_adjustments)
    ? (ev.teacher_adjustments as Array<{ reason: string; adjusted_at: string }>)
    : []
  const narrative = (ev.narrative ?? null) as null | { model?: string; generated_at?: string }
  return {
    metrics,
    covered,
    missing,
    rule: typeof ev.rule === 'string' ? ev.rule : '',
    generatedAt: typeof ev.generated_at === 'string' ? ev.generated_at : '',
    adjustments,
    narrative,
  }
})

async function openPeerInspect(row: EvaluationDashboardRow) {
  if (!selectedCycle.value || loadingPeerInspect.value) return
  const cycleId = selectedCycle.value.id
  peerInspectTarget.value = row
  peerInspectList.value = []
  loadingPeerInspect.value = true
  clearNotices()
  try {
    const data = await evaluationApi.submissions(cycleId, {
      student_id: row.student_id, source: 'peer',
    })
    if (selectedCycleId.value === cycleId) peerInspectList.value = data.items
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    loadingPeerInspect.value = false
  }
}

async function togglePeerValidity(item: CycleSubmission, isValid: boolean) {
  if (!selectedCycle.value || !peerInspectTarget.value || saving.value) return
  let reason = ''
  if (!isValid) {
    const input = window.prompt('请填写标记该条互评无效的原因（例如：敷衍打分、恶意低分等）：')?.trim()
    if (!input) return
    reason = input
  }
  saving.value = true
  clearNotices()
  try {
    await evaluationApi.setPeerValidity(selectedCycle.value.id, item.id, isValid, reason)
    message.value = isValid ? '已恢复该条互评有效并重算成绩' : '已标记该条互评无效并重算成绩'
    await Promise.all([
      loadCycleData(),
      openPeerInspect(peerInspectTarget.value),
    ])
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

async function openVersions(resultId: number, title: string) {
  if (loadingVersions.value) return
  showVersionsPanel.value = true
  versionsTitle.value = title
  versionItems.value = []
  loadingVersions.value = true
  clearNotices()
  try {
    versionItems.value = await evaluationApi.resultVersions(resultId)
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    loadingVersions.value = false
  }
}

async function saveTeacherEvaluation(event: SubmitEvent) {
  if (!selectedCycle.value || !teacherTarget.value || saving.value) return
  const row = teacherTarget.value
  const isTeacher = evaluationMode.value === 'teacher'
  const advance = isTeacher && event.submitter?.getAttribute('value') === 'next'
  if (evaluationMode.value === 'ai' && !aiAdjustReason.value.trim()) {
    clearNotices()
    errorMessage.value = '修改小叮当评价必须填写修正原因'
    return
  }
  saving.value = true
  clearNotices()
  try {
    const payload = {
      scores: (isTeacher ? teacherDimensions.value : selectedCycle.value.dimensions).map((dimension) => ({
        dimension_id: dimension.id,
        score: teacherScores[dimension.id],
        comment: teacherComments[dimension.id] ?? '',
      })),
      overall_comment: teacherOverallComment.value.trim(),
    }
    if (isTeacher) {
      await evaluationApi.saveSubmission(selectedCycle.value.id, {
        ...payload, source: 'teacher', student_id: teacherTarget.value.student_id,
      })
    } else {
      await evaluationApi.editAi(
        selectedCycle.value.id, teacherTarget.value.student_id,
        { ...payload, adjust_reason: aiAdjustReason.value.trim() },
      )
    }
    teacherTarget.value = null
    message.value = isTeacher
      ? `已保存${row.student_name}的教师评价`
      : '小叮当草稿已修改，请审核后再发布'
    if (await refreshAfterSave() && advance) {
      const next = pendingTeachers.value.find((item) => item.student_id !== row.student_id)
      if (next) await openTeacherEvaluation(next)
    }
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

async function generateAiNarrative() {
  if (!selectedCycle.value || !teacherTarget.value) return
  saving.value = true
  clearNotices()
  try {
    const data = await evaluationApi.narrativeAi(
      selectedCycle.value.id, teacherTarget.value.student_id,
    )
    teacherOverallComment.value = data.overall_comment ?? teacherOverallComment.value
    message.value = '已生成小叮当评语，可继续编辑后保存'
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

async function generateAiDrafts() {
  if (!selectedCycle.value || !dashboard.value) return
  const studentIds = dashboard.value.students
    .filter((item) => item.ai_status === 'missing' || item.ai_status === 'rejected')
    .slice(0, 10)
    .map((item) => item.student_id)
  if (!studentIds.length) {
    message.value = '当前没有待生成的小叮当评价草稿'
    return
  }
  saving.value = true
  clearNotices()
  try {
    const data = await evaluationApi.generateAi(selectedCycle.value.id, studentIds)
    message.value = `已生成 ${data.generated} 份草稿，其中 ${data.data_insufficient} 份数据不足。`
    await loadCycleData()
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

async function reviewAi(row: EvaluationDashboardRow, action: 'approve' | 'reject') {
  if (!selectedCycle.value) return
  saving.value = true
  clearNotices()
  try {
    await evaluationApi.reviewAi(selectedCycle.value.id, row.student_id, action)
    message.value = action === 'approve' ? '小叮当评价已批准并计入综合分' : '小叮当评价已驳回'
    await loadCycleData()
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

async function handleReview(row: EvaluationDashboardRow, status: 'approved' | 'rejected') {
  if (!row.review_request) return
  const response = window.prompt(
    status === 'approved' ? '请填写修正或处理说明' : '请填写不予调整的理由',
  )?.trim()
  if (!response) return
  saving.value = true
  clearNotices()
  try {
    await evaluationApi.handleReview(row.review_request.id, status, response)
    message.value = '复核申请已处理并记录'
    await loadCycleData()
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

async function publishAll() {
  if (!selectedCycle.value || !publishSelection.value.length) {
    errorMessage.value = '请至少勾选一名评价来源完整的学生'
    return
  }
  if (!window.confirm(`确认向勾选的 ${publishSelection.value.length} 名学生发布评价吗？`)) return
  saving.value = true
  clearNotices()
  try {
    const data = await evaluationApi.publish(selectedCycle.value.id, publishSelection.value)
    message.value = `已发布 ${data.published} 人，因评价来源不完整跳过 ${data.skipped} 人。`
    await Promise.all([loadCycles(), loadCycleData()])
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

async function forcePublish(row: EvaluationDashboardRow) {
  if (!selectedCycle.value || !row.can_force_publish) return
  const reason = window.prompt(
    `“${row.student_name}”的评价来源不完整。请输入本次特殊发布原因（将向学生展示并写入版本记录）：`,
  )?.trim()
  if (!reason) return
  const confirmText = selectedCycle.value.partial_credit_enabled
    ? '当前周期已开启“缺失来源归一化”，特殊发布将按已有来源权重计算暂定综合分。确认继续吗？'
    : '特殊发布不会补算缺失来源，综合分将显示为“—”。确认继续吗？'
  if (!window.confirm(confirmText)) return
  saving.value = true
  clearNotices()
  try {
    const data = await evaluationApi.publish(
      selectedCycle.value.id, [row.student_id], true, reason,
    )
    if (data.published) {
      message.value = `已特殊发布 ${row.student_name} 的不完整评价，并记录发布原因。`
    } else {
      const blocker = data.skipped_students[0]?.blockers[0]?.message ?? '未满足特殊发布条件'
      errorMessage.value = blocker
    }
    await Promise.all([loadCycles(), loadCycleData()])
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

async function withdrawResult(row: EvaluationDashboardRow) {
  if (!row.result_id || !window.confirm(`确认撤回 ${row.student_name} 的评价结果吗？`)) return
  saving.value = true
  clearNotices()
  try {
    await evaluationApi.withdrawResult(row.result_id)
    message.value = '评价结果已撤回，可修改后重新发布。历史版本仍保留在后台。'
    await Promise.all([loadCycles(), loadCycleData()])
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

async function lookupPeerTarget() {
  if (!selectedCycle.value || !studentNumber.value.trim()) return
  saving.value = true
  clearNotices()
  try {
    peerTarget.value = await evaluationApi.peerTarget(selectedCycle.value.id, studentNumber.value.trim())
    const existing = submissions.value.find((item) => item.student_id === peerTarget.value?.student_id)
    selectedCycle.value.dimensions.forEach((dimension) => {
      const score = existing?.scores.find((item) => item.dimension_id === dimension.id)
      peerScores[dimension.id] = score?.score ?? ''
      peerComments[dimension.id] = score?.comment ?? ''
    })
    peerOverallComment.value = existing?.overall_comment ?? ''
  } catch (error) {
    peerTarget.value = null
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

async function savePeerEvaluation() {
  if (!selectedCycle.value || !peerTarget.value) return
  saving.value = true
  clearNotices()
  try {
    await evaluationApi.saveSubmission(selectedCycle.value.id, {
      source: 'peer',
      student_number: peerTarget.value.student_number,
      scores: selectedCycle.value.dimensions.map((dimension) => ({
        dimension_id: dimension.id,
        score: peerScores[dimension.id],
        comment: peerComments[dimension.id] ?? '',
      })),
      overall_comment: peerOverallComment.value.trim(),
    })
    message.value = peerTarget.value.already_evaluated ? '互评内容已更新' : '互评已提交，感谢你的认真反馈'
    peerTarget.value = null
    studentNumber.value = ''
    await loadCycleData()
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

async function requestReview(result: EvaluationResult) {
  const reason = (reviewReasons[result.id] ?? '').trim()
  if (!reason) {
    errorMessage.value = '请先填写复核理由'
    return
  }
  saving.value = true
  clearNotices()
  try {
    await evaluationApi.requestReview(result.id, reason)
    message.value = '复核申请已提交，老师处理后会保留处理记录。'
    results.value = (await evaluationApi.results()).items
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

watch(selectedCycleId, async () => {
  peerTarget.value = null
  teacherTarget.value = null
  aiCurrentSubmission.value = null
  peerInspectTarget.value = null
  peerInspectList.value = []
  showVersionsPanel.value = false
  showBatchForm.value = false
  batchPreview.value = null
  batchSelection.value = []
  if (!loading.value) {
    try { await loadCycleData() }
    catch (error) { errorMessage.value = errorText(error) }
  }
})

watch(() => [
  batchSelection.value.join(','), batchOverwrite.value, batchOverallComment.value,
  JSON.stringify(batchScores), JSON.stringify(batchComments),
], () => { batchPreview.value = null })

onMounted(initialize)
</script>

<template>
  <AppShell title="学生评价" subtitle="学生互评、教师评价与小叮当学习数据评价">
    <div class="page-heading">
      <div>
        <p class="eyebrow">三维成长评价</p>
        <h2>{{ isManager ? '班级评价管理' : '我的成长评价' }}</h2>
        <p class="muted">{{ isManager ? '创建周期、跟踪全班进度、审核并发布评价。' : '完成匿名互评，查看老师发布的个人成长建议。' }}</p>
      </div>
      <div v-if="isManager" class="actions">
        <button class="button ghost" @click="showCycleForm ? (showCycleForm = false, editingCycleId = null) : openCreateCycleForm()">{{ showCycleForm ? '收起' : '新建评价周期' }}</button>
        <a v-if="selectedCycle" class="button ghost" :href="evaluationApi.exportUrl(selectedCycle.id)">导出 Excel</a>
      </div>
    </div>

    <p v-if="message" class="success" role="status">{{ message }}</p>
    <p v-if="errorMessage" class="notice" role="alert">{{ errorMessage }}</p>

    <form v-if="isManager && showCycleForm" class="card panel cycle-form" @submit.prevent="saveCycle">
      <div class="section-title"><div><p class="eyebrow">周期设置</p><h2>{{ editingCycleId ? '编辑草稿评价周期' : '新建评价周期' }}</h2></div><span>来源与维度权重均需合计 100%</span></div>
      <div class="form-grid">
        <div class="form-field"><label>课程</label><select v-model.number="cycleForm.course_id" :disabled="Boolean(editingCycleId)" required @change="courseChanged"><option :value="0" disabled>请选择</option><option v-for="item in courses" :key="item.id" :value="item.id">{{ item.name }}</option></select></div>
        <div class="form-field"><label>班级</label><select v-model.number="cycleForm.learning_class_id" :disabled="Boolean(editingCycleId)" required><option :value="0" disabled>请选择</option><option v-for="item in selectedCourse?.classes ?? []" :key="item.id" :value="item.id">{{ item.name }}</option></select></div>
        <div class="form-field full"><label>评价标题</label><input v-model="cycleForm.title" required maxlength="120" placeholder="例如：十月学习成长评价" /></div>
        <div class="form-field"><label>开始时间</label><input v-model="cycleForm.starts_at" type="datetime-local" required /></div>
        <div class="form-field"><label>截止时间</label><input v-model="cycleForm.ends_at" type="datetime-local" required /></div>
        <div class="form-field"><label>每人最少互评人数</label><input v-model.number="cycleForm.required_peer_count" type="number" min="1" max="20" required /></div>
      </div>
      <div class="weight-grid">
        <label>教师评价权重<input v-model="cycleForm.teacher_weight" type="number" min="0" max="100" step="0.01" /></label>
        <label>学生互评权重<input v-model="cycleForm.peer_weight" type="number" min="0" max="100" step="0.01" /></label>
        <label>小叮当权重<input v-model="cycleForm.ai_weight" type="number" min="0" max="100" step="0.01" /></label>
      </div>
      <div class="rule-grid">
        <div class="form-field">
          <label>练习计分策略</label>
          <select v-model="cycleForm.practice_score_policy">
            <option value="best">取最佳成绩</option>
            <option value="latest">取最近成绩</option>
          </select>
        </div>
        <div class="form-field">
          <label>练习每日计入上限（0 为不限）</label>
          <input v-model.number="cycleForm.practice_daily_cap" type="number" min="0" max="50" />
        </div>
        <div class="form-field">
          <label>迟到折算出勤权重（0~1）</label>
          <input v-model="cycleForm.attendance_late_weight" type="number" min="0" max="1" step="0.05" />
        </div>
        <label class="inline-check rule-check">
          <input v-model="cycleForm.partial_credit_enabled" type="checkbox" />
          来源缺失时按已有来源归一化计算暂定综合分
        </label>
      </div>
      <div class="dimension-editor">
        <div class="section-title"><h3>评价维度与小叮当指标绑定</h3><button class="button ghost compact" type="button" @click="addDimension">添加维度</button></div>
        <div v-for="(item, index) in cycleForm.dimensions" :key="index" class="dimension-block">
          <div class="dimension-row">
            <input v-model="item.name" required maxlength="80" aria-label="维度名称" placeholder="维度名称" />
            <input v-model="item.description" maxlength="240" aria-label="维度说明" placeholder="评价说明" />
            <label>权重<input v-model="item.weight" type="number" min="0.01" max="100" step="0.01" required /></label>
            <button class="text-button danger" type="button" :disabled="cycleForm.dimensions.length === 1" @click="removeDimension(index)">移除</button>
          </div>
          <div class="metric-chips">
            <span class="metric-label">绑定指标：</span>
            <label v-for="metric in METRIC_OPTIONS" :key="metric.key" class="metric-chip" :class="{ active: item.metrics.includes(metric.key) }">
              <input type="checkbox" :checked="item.metrics.includes(metric.key)" @change="toggleDimensionMetric(index, metric.key)" />
              {{ metric.label }}
            </label>
          </div>
          <small>同一维度内所选指标等权计算。需要单独设置闯关占比时，可添加维度并只勾选闯关得分。</small>
        </div>
      </div>
      <div class="actions"><button class="button primary" :disabled="saving">{{ editingCycleId ? '保存修改' : '创建周期' }}</button><button class="button ghost" type="button" @click="showCycleForm = false; editingCycleId = null">取消</button></div>
    </form>

    <section class="card panel cycle-picker">
      <div class="form-field">
        <label for="evaluation-cycle">评价周期</label>
        <select id="evaluation-cycle" v-model.number="selectedCycleId" :disabled="loading || saving">
          <option :value="0">{{ loading ? '正在加载…' : '请选择评价周期' }}</option>
          <option v-for="cycle in cycles" :key="cycle.id" :value="cycle.id">{{ cycle.title }} · {{ cycle.status_label }}</option>
        </select>
      </div>
      <div v-if="selectedCycle" class="cycle-meta">
        <span class="status" :class="`status-${selectedCycle.status}`">{{ selectedCycle.status_label }}</span>
        <span>{{ selectedCycle.course_name }} · {{ selectedCycle.learning_class_name }}</span>
        <span>{{ localizedDate(selectedCycle.starts_at) }} 至 {{ localizedDate(selectedCycle.ends_at) }}</span>
        <span>教师 {{ selectedCycle.teacher_weight }}% · 互评 {{ selectedCycle.peer_weight }}% · 小叮当 {{ selectedCycle.ai_weight }}%</span>
        <span>练习{{ selectedCycle.practice_score_policy === 'latest' ? '取最近' : '取最佳' }}{{ selectedCycle.practice_daily_cap ? `（日限 ${selectedCycle.practice_daily_cap} 次）` : '' }} · 迟到折算 {{ Math.round(Number(selectedCycle.attendance_late_weight) * 100) }}%{{ selectedCycle.partial_credit_enabled ? ' · 缺失归一化' : '' }}</span>
      </div>
      <div v-if="isManager && selectedCycle" class="actions cycle-actions">
        <button v-if="teacherCycleEditable && pendingTeachers[0]" class="button primary" :disabled="saving || openingTeacher" @click="openTeacherEvaluation(pendingTeachers[0])">开始教师评价（剩 {{ pendingTeachers.length }} 人）</button>
        <button v-if="selectedCycle.status === 'draft'" class="button ghost" :disabled="saving" @click="openEditCycleForm">编辑周期设置</button>
        <button v-if="selectedCycle.status === 'draft'" class="button ghost" :disabled="saving" @click="setCycleStatus('open')">开放评价</button>
        <button v-if="selectedCycle.status === 'open'" class="button ghost" :disabled="saving" @click="setCycleStatus('review')">截止互评并审核</button>
        <button v-if="selectedCycle.status === 'review'" class="button ghost" :disabled="saving" @click="setCycleStatus('open')">重新开放</button>
        <button v-if="!['published','archived'].includes(selectedCycle.status)" class="button ghost" :disabled="saving" @click="generateAiDrafts">分批生成小叮当草稿</button>
        <button v-if="!['published','archived'].includes(selectedCycle.status)" class="button primary" :disabled="saving || !publishSelection.length" @click="publishAll">发布勾选结果（{{ publishSelection.length }}）</button>
        <button v-if="selectedCycle.status === 'published'" class="button ghost" :disabled="saving" @click="setCycleStatus('archived')">归档周期</button>
      </div>
    </section>

    <form v-if="isManager && showBatchForm && selectedCycle" class="card panel evaluation-form batch-form" @submit.prevent="submitTeacherBatch">
      <div class="section-title"><div><h2>批量评价 {{ batchSelection.length }} 名学生</h2><p class="muted">所选学生使用同一组分数和评语。默认跳过已有评价的学生。</p></div><button type="button" class="text-button" :disabled="saving" @click="showBatchForm = false">关闭</button></div>
      <div class="actions score-presets" aria-label="按各项满分比例填分">
        <span>统一填分</span>
        <button v-for="percent in [80, 90, 100]" :key="percent" type="button" class="button ghost compact" :disabled="saving" @click="fillTeacherScores(batchScores, percent)">{{ percent === 100 ? '满分' : `${percent}%` }}</button>
      </div>
      <div class="score-form-grid">
        <div v-for="dimension in teacherDimensions" :key="dimension.id" class="score-field quick-score-field">
          <div><strong>{{ dimension.name }}</strong><span>满分 {{ Number(dimension.max_score) }}</span></div>
          <input v-model="batchScores[dimension.id]" type="number" min="0" :max="dimension.max_score" step="0.01" required :aria-label="`批量${dimension.name}得分`" />
          <input v-if="showBatchComments" v-model="batchComments[dimension.id]" class="dimension-comment" maxlength="1000" :aria-label="`批量${dimension.name}评语`" placeholder="统一维度反馈（选填）" />
        </div>
      </div>
      <button type="button" class="text-button comment-toggle" :aria-expanded="showBatchComments" @click="showBatchComments = !showBatchComments">{{ showBatchComments ? '收起逐项评语' : '填写逐项评语（选填）' }}</button>
      <div class="form-field"><label for="batch-overall-comment">统一综合评语（选填）</label><textarea id="batch-overall-comment" v-model="batchOverallComment" maxlength="3000" /></div>
      <label class="inline-check overwrite-check"><input v-model="batchOverwrite" type="checkbox" /> 允许覆盖已存在的教师评价</label>
      <p v-if="batchOverwrite" class="warning-text">覆盖会替换所选学生原有的全部教师维度分数和评语；已发布结果仍不会被修改。</p>
      <section v-if="batchPreview" class="batch-preview">
        <strong>提交预览</strong>
        <div><span>选中 {{ batchPreview.requested }} 人</span><span>新增 {{ batchPreview.will_create }} 人</span><span>覆盖 {{ batchPreview.will_overwrite }} 人</span><span>跳过 {{ batchPreview.will_skip }} 人</span></div>
        <ul v-if="batchPreview.skipped_students.length"><li v-for="item in batchPreview.skipped_students" :key="item.student_id">{{ item.student_name }}：{{ item.reason }}</li></ul>
      </section>
      <div class="actions">
        <button type="submit" :class="['button', batchPreview ? 'ghost' : 'primary']" :disabled="saving || !batchSelection.length">{{ batchOverwrite ? '预览覆盖范围' : '批量保存' }}</button>
        <button v-if="batchPreview" type="button" class="button primary" :disabled="saving || !batchPreview.eligible" @click="saveTeacherBatch">确认批量保存（{{ batchPreview.eligible }} 人）</button>
        <button type="button" class="button ghost" :disabled="saving" @click="showBatchForm = false">取消</button>
      </div>
    </form>

    <form v-if="isManager && teacherTarget && selectedCycle" ref="teacherForm" class="card panel evaluation-form" @submit.prevent="saveTeacherEvaluation($event)">
      <div class="section-title"><div><p class="eyebrow">{{ evaluationMode === 'teacher' ? '教师评价' : '小叮当评价草稿' }}</p><h2>{{ teacherTarget.student_name }}（{{ teacherTarget.student_number }}）</h2><small v-if="evaluationMode === 'teacher'" class="muted">本班待评 {{ pendingTeachers.length }} 人</small></div><button type="button" class="text-button" :disabled="saving" @click="teacherTarget = null">关闭</button></div>
      <section v-if="evaluationMode === 'ai' && aiCurrentSubmission" class="evidence-panel">
        <div class="evidence-head">
          <strong>小叮当学习数据依据</strong>
          <small v-if="aiEvidenceView.generatedAt">生成于 {{ localizedDate(aiEvidenceView.generatedAt) }} · {{ aiEvidenceView.rule || '规则引擎' }}</small>
        </div>
        <div class="evidence-modules">
          <span v-for="mod in aiEvidenceView.covered" :key="`cov-${mod}`" class="mini-status done">已覆盖：{{ mod }}</span>
          <span v-for="mod in aiEvidenceView.missing" :key="`mis-${mod}`" class="mini-status rejected">缺失：{{ mod }}</span>
          <span v-if="!aiEvidenceView.covered.length && !aiEvidenceView.missing.length" class="muted">本周期暂无可用学习模块数据</span>
        </div>
        <div v-if="aiEvidenceView.metrics.length" class="evidence-metrics">
          <article v-for="metric in aiEvidenceView.metrics" :key="metric.key">
            <small>{{ metric.label }}</small>
            <strong>{{ metric.value }}</strong>
          </article>
        </div>
        <div v-if="aiEvidenceView.narrative?.model" class="evidence-note">
          AI 评语模型：{{ aiEvidenceView.narrative.model }}（{{ aiEvidenceView.narrative.generated_at ? localizedDate(aiEvidenceView.narrative.generated_at) : '' }}）
        </div>
        <div v-if="aiEvidenceView.adjustments.length" class="evidence-adjustments">
          <strong>历史修正记录（最近 {{ aiEvidenceView.adjustments.length }} 次）</strong>
          <ul>
            <li v-for="(adj, idx) in aiEvidenceView.adjustments" :key="idx">
              {{ localizedDate(adj.adjusted_at) }}：{{ adj.reason }}
            </li>
          </ul>
        </div>
      </section>
      <div v-if="evaluationMode === 'teacher'" class="actions score-presets" aria-label="按各项满分比例填分">
        <span>统一填分</span>
        <button v-for="percent in [80, 90, 100]" :key="percent" type="button" class="button ghost compact" :disabled="saving" @click="fillTeacherScores(teacherScores, percent)">{{ percent === 100 ? '满分' : `${percent}%` }}</button>
      </div>
      <div class="score-form-grid">
        <div v-for="dimension in (evaluationMode === 'teacher' ? teacherDimensions : selectedCycle.dimensions)" :key="dimension.id" class="score-field" :class="{ 'quick-score-field': evaluationMode === 'teacher' }">
          <div><strong>{{ dimension.name }}</strong><span>{{ evaluationMode === 'teacher' ? `满分 ${Number(dimension.max_score)}` : `权重 ${dimension.weight}%` }}</span></div>
          <input v-model="teacherScores[dimension.id]" type="number" min="0" :max="dimension.max_score" step="0.01" required :aria-label="`${dimension.name}得分`" />
          <input v-if="evaluationMode === 'ai' || showTeacherComments" v-model="teacherComments[dimension.id]" class="dimension-comment" maxlength="1000" :aria-label="`${dimension.name}评语`" placeholder="维度反馈（选填）" />
        </div>
      </div>
      <button v-if="evaluationMode === 'teacher'" type="button" class="text-button comment-toggle" :aria-expanded="showTeacherComments" @click="showTeacherComments = !showTeacherComments">{{ showTeacherComments ? '收起逐项评语' : '填写逐项评语（选填）' }}</button>
      <div class="form-field"><label for="teacher-overall-comment">{{ evaluationMode === 'teacher' ? '教师综合评语（选填）' : '小叮当综合建议' }}</label><textarea id="teacher-overall-comment" v-model="teacherOverallComment" maxlength="3000" placeholder="主要优点、待改进项和下一阶段建议" /></div>
      <div v-if="evaluationMode === 'ai'" class="form-field"><label>修正原因（必填，将记入审计）</label><textarea v-model="aiAdjustReason" maxlength="500" placeholder="说明为何调整小叮当自动评分或评语" /></div>
      <div class="actions">
        <button v-if="evaluationMode === 'ai'" type="button" class="button ghost" :disabled="saving" @click="generateAiNarrative">生成AI评语</button>
        <button v-if="evaluationMode === 'teacher' && nextTeacher" type="submit" value="next" class="button primary" :disabled="saving || openingTeacher">保存并评下一位</button>
        <button type="submit" :class="['button', evaluationMode === 'teacher' && nextTeacher ? 'ghost' : 'primary']" :disabled="saving || openingTeacher">{{ evaluationMode === 'teacher' ? '保存教师评价' : '保存小叮当草稿' }}</button>
        <button type="button" class="button ghost" :disabled="saving" @click="teacherTarget = null">取消</button>
      </div>
    </form>

    <template v-if="isManager && dashboard && selectedCycle">
      <section class="stat-grid">
        <article><small>班级学生</small><strong>{{ dashboard.summary.student_count }}</strong><span>人</span></article>
        <article><small>互评已完成</small><strong>{{ dashboard.summary.peer_completed }}</strong><span>人</span></article>
        <article><small>教师已评价</small><strong>{{ dashboard.summary.teacher_completed }}</strong><span>人</span></article>
        <article><small>小叮当待审核</small><strong>{{ dashboard.summary.ai_pending_review }}</strong><span>份</span></article>
        <article><small>已发布</small><strong>{{ dashboard.summary.published }}</strong><span>人</span></article>
        <article><small>待处理复核</small><strong>{{ dashboard.summary.pending_reviews }}</strong><span>份</span></article>
      </section>

      <section v-if="peerInspectTarget" class="card panel inspect-panel">
        <div class="section-title">
          <div>
            <p class="eyebrow">互评明细与异常剔除</p>
            <h2>{{ peerInspectTarget.student_name }}（{{ peerInspectTarget.student_number }}）收到的互评</h2>
          </div>
          <button type="button" class="text-button" @click="peerInspectTarget = null">关闭</button>
        </div>
        <p v-if="loadingPeerInspect" class="muted">正在加载互评明细…</p>
        <p v-else-if="!peerInspectList.length" class="muted">该学生暂未收到互评记录。</p>
        <div v-else class="peer-inspect-list">
          <article v-for="item in peerInspectList" :key="item.id" class="peer-inspect-card" :class="{ invalid: !item.is_valid }">
            <div class="peer-inspect-head">
              <div>
                <strong>评价人：{{ item.evaluator_name || '未知' }}</strong>
                <small v-if="item.evaluator_number">（{{ item.evaluator_number }}）</small>
                <span :class="['mini-status', item.is_valid ? 'done' : 'rejected']">{{ item.is_valid ? '有效' : '已标记无效' }}</span>
              </div>
              <div class="actions">
                <small v-if="item.submitted_at" class="muted">{{ localizedDate(item.submitted_at) }}</small>
                <button v-if="item.is_valid && teacherCycleEditable" type="button" class="text-button danger" :disabled="saving" @click="togglePeerValidity(item, false)">标记无效</button>
                <button v-else-if="!item.is_valid && teacherCycleEditable" type="button" class="text-button" :disabled="saving" @click="togglePeerValidity(item, true)">恢复有效</button>
              </div>
            </div>
            <div class="peer-score-chips">
              <span v-for="sc in item.scores" :key="sc.dimension_id">{{ sc.dimension_name }}：<strong>{{ sc.score }}</strong>/{{ sc.max_score }}<em v-if="sc.comment">（{{ sc.comment }}）</em></span>
            </div>
            <p v-if="item.overall_comment" class="peer-comment">综合评语：{{ item.overall_comment }}</p>
            <p v-if="!item.is_valid && item.invalid_reason" class="warning-text">无效原因：{{ item.invalid_reason }}</p>
          </article>
        </div>
      </section>

      <section v-if="showVersionsPanel" class="card panel inspect-panel">
        <div class="section-title">
          <div><p class="eyebrow">发布历史版本</p><h2>{{ versionsTitle }}</h2></div>
          <button type="button" class="text-button" @click="showVersionsPanel = false">关闭</button>
        </div>
        <p v-if="loadingVersions" class="muted">正在加载历史版本…</p>
        <p v-else-if="!versionItems.length" class="muted">暂无历史发布版本。</p>
        <div v-else class="version-list">
          <article v-for="ver in versionItems" :key="ver.id" class="version-card">
            <div class="peer-inspect-head">
              <div>
                <strong>第 {{ ver.version }} 版</strong>
                <span v-if="ver.snapshot.is_forced_publish" class="mini-status draft">特殊发布</span>
                <span v-else-if="ver.snapshot.is_provisional" class="mini-status draft">暂定分</span>
                <span v-else class="mini-status done">正式发布</span>
              </div>
              <small class="muted">{{ localizedDate(ver.created_at) }} · {{ ver.published_by_name }}</small>
            </div>
            <div class="peer-score-chips">
              <span>综合分：<strong>{{ ver.snapshot.composite_score ?? '—' }}</strong></span>
              <span>教师：{{ ver.snapshot.teacher_score ?? '—' }}</span>
              <span>互评：{{ ver.snapshot.peer_score ?? '—' }}</span>
              <span>小叮当：{{ ver.snapshot.ai_score ?? '—' }}</span>
            </div>
            <p v-if="ver.snapshot.publish_reason" class="warning-text">发布说明：{{ ver.snapshot.publish_reason }}</p>
            <small v-if="ver.snapshot.rule_snapshot?.source_weights" class="muted">
              当时规则：师 {{ ver.snapshot.rule_snapshot.source_weights.teacher }}% / 生 {{ ver.snapshot.rule_snapshot.source_weights.peer }}% / 叮 {{ ver.snapshot.rule_snapshot.source_weights.ai }}%
              · 练习{{ ver.snapshot.rule_snapshot.practice_score_policy === 'latest' ? '取最近' : '取最佳' }}
              · 迟到权重 {{ ver.snapshot.rule_snapshot.attendance_late_weight ?? '1.00' }}
            </small>
          </article>
        </div>
      </section>

      <section class="card panel table-wrap">
        <div class="section-title"><div><p class="eyebrow">全班进度</p><h2>学生评价情况</h2></div><div v-if="teacherCycleEditable" class="actions batch-toolbar"><button v-if="pendingTeachers.length" type="button" class="button ghost compact" :disabled="saving || openingTeacher" @click="batchEvaluatePending">批量评价待评学生（{{ pendingTeachers.length }}）</button><button type="button" class="button ghost compact" :disabled="saving || openingTeacher || !batchSelection.length" @click="openBatchEvaluation">批量评价已勾选（{{ batchSelection.length }}）</button></div></div>
        <table class="data-table">
          <thead><tr><th>批量</th><th>发布</th><th>学生</th><th>互评进度</th><th>教师评价</th><th>小叮当</th><th>三来源分数</th><th>综合分</th><th>异常</th><th>操作</th></tr></thead>
          <tbody>
            <tr v-for="row in dashboard.students" :key="row.student_id">
              <td><input v-if="!row.is_published && !['published','archived'].includes(selectedCycle.status)" v-model="batchSelection" type="checkbox" :value="row.student_id" :disabled="saving || openingTeacher" :aria-label="`选择批量评价${row.student_name}`" /><span v-else>—</span></td>
              <td><input v-if="!row.is_published" v-model="publishSelection" type="checkbox" :value="row.student_id" :disabled="!row.can_publish" :aria-label="`选择发布${row.student_name}`" /><span v-else :class="['mini-status', row.is_forced_publish ? 'draft' : 'done']">{{ row.is_forced_publish ? '特殊发布' : '已发布' }}</span></td>
              <td><strong>{{ row.student_name }}</strong><br /><small>{{ row.student_number }}</small></td>
              <td>完成 {{ row.peer_given }}/{{ row.peer_required }}<br /><small>收到 {{ row.peer_received }} 份</small></td>
              <td><span :class="['mini-status', row.teacher_done ? 'done' : 'pending']">{{ row.teacher_done ? '已完成' : '待评价' }}</span></td>
              <td><span :class="['mini-status', row.ai_status]">{{ { missing: '未生成', draft: '待审核', approved: '已批准', rejected: '已驳回' }[row.ai_status] }}</span><br /><small v-if="row.ai_data_sufficient === false">数据不足{{ row.ai_missing_modules?.length ? `（缺：${row.ai_missing_modules.join('、')}）` : '' }}</small></td>
              <td><small>师 {{ row.teacher_score ?? '—' }} / 生 {{ row.peer_score ?? '—' }} / 叮 {{ row.ai_score ?? '—' }}</small></td>
              <td><strong>{{ row.composite_score ?? '—' }}</strong></td>
              <td><span v-if="row.warnings.length" class="warning-text">{{ row.warnings.join('、') }}</span><span v-else class="muted">正常</span><small v-if="row.review_request" class="review-alert">复核：{{ row.review_request.reason }}</small></td>
              <td><div class="row-actions"><template v-if="!row.is_published"><button v-if="teacherCycleEditable" class="text-button" :disabled="saving || openingTeacher" @click="openTeacherEvaluation(row)">{{ row.teacher_done ? '修改教师评价' : '教师评价' }}</button><button v-if="row.ai_status !== 'missing'" class="text-button" :disabled="saving || openingTeacher" @click="openAiEvaluation(row)">{{ row.ai_data_sufficient ? '编辑小叮当' : '查看小叮当依据' }}</button><button v-if="row.ai_status === 'draft' && row.ai_data_sufficient" class="text-button" @click="reviewAi(row, 'approve')">批准小叮当</button><button v-if="row.ai_status === 'draft'" class="text-button danger" @click="reviewAi(row, 'reject')">驳回</button><button v-if="row.can_force_publish" class="text-button warning-action" :disabled="saving" @click="forcePublish(row)">特殊发布</button></template><button class="text-button" :disabled="loadingPeerInspect" @click="openPeerInspect(row)">互评明细（{{ row.peer_received }}）</button><button v-if="row.result_id && row.version > 0" class="text-button" :disabled="loadingVersions" @click="openVersions(row.result_id, `${row.student_name} 的历史版本`)">历史版本（v{{ row.version }}）</button><template v-if="row.review_request?.status === 'pending'"><button class="text-button" @click="handleReview(row, 'approved')">处理复核</button><button class="text-button danger" @click="handleReview(row, 'rejected')">拒绝复核</button></template><button v-if="row.is_published" class="text-button danger" @click="withdrawResult(row)">撤回结果</button></div></td>
            </tr>
          </tbody>
        </table>
      </section>
    </template>

    <template v-if="!isManager && selectedCycle">
      <section v-if="selectedCycle.status === 'open'" class="card panel peer-panel">
        <div class="section-title"><div><p class="eyebrow">学生互评</p><h2>按学号选择本班同学</h2></div><span>已完成 {{ peerCompleted }}/{{ selectedCycle.required_peer_count }}</span></div>
        <p class="muted">输入同学的学号并确认姓名。学生端仅显示匿名汇总，老师可在必要时追溯记录。</p>
        <form class="lookup-form" @submit.prevent="lookupPeerTarget"><input v-model="studentNumber" maxlength="32" placeholder="请输入同学学号" required /><button class="button primary" :disabled="saving">查找并确认</button></form>
      </section>

      <form v-if="peerTarget && selectedCycle.status === 'open'" class="card panel evaluation-form" @submit.prevent="savePeerEvaluation">
        <div class="target-confirm"><span>本次评价对象</span><strong>{{ peerTarget.student_name }}</strong><small>学号 {{ peerTarget.student_number }}</small><em v-if="peerTarget.already_evaluated">将更新此前提交</em></div>
        <div class="score-form-grid">
          <div v-for="dimension in selectedCycle.dimensions" :key="dimension.id" class="score-field">
            <div><strong>{{ dimension.name }}</strong><span>满分 {{ dimension.max_score }}</span></div>
            <input v-model="peerScores[dimension.id]" type="number" min="0" :max="dimension.max_score" step="0.01" required :aria-label="`${dimension.name}得分`" />
            <input v-model="peerComments[dimension.id]" maxlength="1000" :aria-label="`${dimension.name}反馈`" placeholder="具体、友善的反馈（选填）" />
          </div>
        </div>
        <div class="form-field"><label>综合评价</label><textarea v-model="peerOverallComment" maxlength="3000" placeholder="写下对同学有帮助的具体建议" /></div>
        <div class="actions"><button class="button primary" :disabled="saving">提交匿名互评</button><button class="button ghost" type="button" @click="peerTarget = null">取消</button></div>
      </form>

      <section v-if="selectedCycle.status !== 'open' && !currentResults.length" class="card panel empty-state"><h3>评价结果尚未发布</h3><p>老师正在汇总教师评价、匿名互评和小叮当学习数据评价。</p></section>

      <section v-if="showVersionsPanel" class="card panel inspect-panel">
        <div class="section-title">
          <div><p class="eyebrow">历史发布版本</p><h2>{{ versionsTitle }}</h2></div>
          <button type="button" class="text-button" @click="showVersionsPanel = false">关闭</button>
        </div>
        <p v-if="loadingVersions" class="muted">正在加载历史版本…</p>
        <p v-else-if="!versionItems.length" class="muted">暂无历史版本。</p>
        <div v-else class="version-list">
          <article v-for="ver in versionItems" :key="ver.id" class="version-card">
            <div class="peer-inspect-head">
              <strong>第 {{ ver.version }} 版</strong>
              <small class="muted">{{ localizedDate(ver.created_at) }}</small>
            </div>
            <div class="peer-score-chips">
              <span>综合分：<strong>{{ ver.snapshot.composite_score ?? '—' }}</strong></span>
              <span>教师：{{ ver.snapshot.teacher_score ?? '—' }}</span>
              <span>互评：{{ ver.snapshot.peer_score ?? '—' }}</span>
              <span>小叮当：{{ ver.snapshot.ai_score ?? '—' }}</span>
            </div>
            <p v-if="ver.snapshot.publish_reason" class="warning-text">发布说明：{{ ver.snapshot.publish_reason }}</p>
          </article>
        </div>
      </section>

      <section v-for="result in currentResults" :key="result.id" class="result-card">
        <div class="result-hero"><div><p class="eyebrow">已发布 · 第 {{ result.version }} 版 <button v-if="result.version > 0" type="button" class="hero-link" @click="openVersions(result.id, `${result.cycle_title} 历史版本`)">查看历史版本</button></p><h2>{{ result.cycle_title }}</h2><span>{{ result.course_name }} · {{ result.learning_class_name }}</span></div><div class="total-score"><small>{{ result.is_complete ? '综合评价' : result.is_provisional ? '暂定综合分' : '来源不完整' }}</small><strong>{{ result.composite_score ?? '—' }}</strong><span v-if="result.composite_score !== null">分</span></div></div>
        <div v-if="result.is_forced_publish" class="incomplete-notice"><strong>{{ result.composite_score !== null ? '本评价为特殊发布，部分来源缺失，已按现有来源权重归一化计算暂定综合分。' : '本评价为特殊发布，部分评价来源尚未完成，系统未计算综合分。' }}</strong><span>发布说明：{{ result.publish_reason }}</span></div>
        <div v-else-if="result.is_provisional" class="incomplete-notice"><strong>本评价为暂定分：部分来源缺失，已按现有来源权重归一化计算。</strong><span>待全部来源完成后将自动更新为正式综合分。</span></div>
        <div class="source-grid"><article><small>教师评价 · 权重 {{ selectedCycle.teacher_weight }}%</small><strong>{{ result.teacher_score ?? '—' }}</strong><span class="contribution">折算贡献 {{ sourceContribution(result.teacher_score, selectedCycle.teacher_weight) }}</span></article><article><small>匿名互评 · 权重 {{ selectedCycle.peer_weight }}%</small><strong>{{ result.peer_score ?? '—' }}</strong><span class="contribution">折算贡献 {{ sourceContribution(result.peer_score, selectedCycle.peer_weight) }}</span></article><article><small>小叮当评价 · 权重 {{ selectedCycle.ai_weight }}%</small><strong>{{ result.ai_score ?? '—' }}</strong><span class="contribution">折算贡献 {{ sourceContribution(result.ai_score, selectedCycle.ai_weight) }}</span></article></div>
        <div class="dimension-result-grid"><article v-for="item in result.dimension_results" :key="item.dimension_id"><div><strong>{{ item.name }}</strong><span>{{ item.score ?? '—' }} 分</span></div><div class="progress-track"><i :style="{ width: `${Math.min(100, Number(item.score ?? 0))}%` }" /></div><small>教师 {{ item.teacher_score ?? '—' }} · 互评 {{ item.peer_score ?? '—' }} · 小叮当 {{ item.ai_score ?? '—' }}</small></article></div>
        <div class="feedback-grid"><article><h3>教师评价</h3><p v-for="text in result.comments.teacher" :key="text">{{ text }}</p><p v-if="!result.comments.teacher.length" class="muted">暂无文字评价</p></article><article><h3>匿名互评汇总</h3><p v-for="text in result.comments.peer" :key="text">{{ text }}</p><p v-if="!result.comments.peer.length" class="muted">暂无文字评价</p></article><article><h3>小叮当建议</h3><p v-for="text in result.comments.ai" :key="text">{{ text }}</p><p v-if="!result.comments.ai.length" class="muted">暂无建议</p></article></div>
        <div class="review-box"><template v-if="result.review_request"><strong>复核申请：{{ { pending: '待老师处理', approved: '已处理并修正', rejected: '不予调整' }[result.review_request.status] }}</strong><p>{{ result.review_request.reason }}</p><p v-if="result.review_request.response">老师回复：{{ result.review_request.response }}</p></template><form v-else @submit.prevent="requestReview(result)"><label>对结果有疑问？可提交一次复核申请</label><textarea v-model="reviewReasons[result.id]" maxlength="3000" placeholder="请具体说明需要复核的内容" required /><button class="button ghost" :disabled="saving">提交复核</button></form></div>
      </section>
    </template>

    <section v-if="!loading && !cycles.length" class="card panel empty-state"><h3>暂无评价周期</h3><p>{{ isManager ? '点击“新建评价周期”开始设置。' : '老师尚未开放评价任务。' }}</p></section>
  </AppShell>
</template>

<style scoped>
.page-heading,.section-title{display:flex;align-items:flex-end;justify-content:space-between;gap:18px;margin-bottom:18px}.page-heading h2,.section-title h2,.section-title h3{margin:4px 0 0}.page-heading>.actions{flex-wrap:nowrap}.card{margin-bottom:20px}.cycle-form{display:grid;gap:20px}.weight-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}.weight-grid label,.dimension-row label{display:grid;gap:7px;color:#59677d;font-size:12px;font-weight:700}.dimension-editor{padding:16px;border:1px solid #e7ebf2;border-radius:13px;background:#fafbfe}.dimension-row{display:grid;grid-template-columns:1fr 2fr 130px auto;gap:10px;align-items:end;margin-top:10px}.compact{padding:7px 10px;font-size:11px}.cycle-picker{display:grid;grid-template-columns:minmax(230px,340px) 1fr;gap:16px;align-items:end}.cycle-meta{display:flex;flex-wrap:wrap;gap:8px 15px;align-items:center;color:#6c7a8f;font-size:12px}.status,.mini-status{display:inline-block;padding:5px 9px;border-radius:999px;font-size:11px;font-weight:800}.status-draft,.mini-status.missing,.mini-status.pending{color:#6c7280;background:#eef1f5}.status-open,.mini-status.done,.mini-status.approved{color:#16715d;background:#ddf7ef}.status-review,.mini-status.draft{color:#8a5a00;background:#fff1cf}.status-published{color:#3048a5;background:#e8ecff}.mini-status.rejected{color:#a63c4a;background:#ffe7eb}.cycle-actions{grid-column:1/-1;padding-top:14px;border-top:1px solid #edf0f5}.evaluation-form{border-top:3px solid #4d65dc}.score-form-grid{display:grid;grid-template-columns:repeat(2,1fr);gap:12px;margin-bottom:16px}.score-field{display:grid;grid-template-columns:1fr 110px;gap:8px;padding:14px;border:1px solid #e5eaf2;border-radius:12px;background:#fafbfe}.score-field>div{display:grid;gap:3px}.score-field span{color:#8290a3;font-size:11px}.score-field input:last-child{grid-column:1/-1}.form-field textarea{min-height:88px}.stat-grid{display:grid;grid-template-columns:repeat(6,1fr);gap:12px;margin-bottom:20px}.stat-grid article{padding:17px;border:1px solid #e5e9f1;border-radius:14px;background:#fff;box-shadow:0 8px 25px rgba(30,45,80,.04)}.stat-grid small{display:block;color:#8390a4}.stat-grid strong{display:inline-block;margin:8px 4px 0 0;font-size:26px;color:#23304a}.stat-grid span{color:#8390a4;font-size:12px}.table-wrap{overflow:auto}.data-table small{color:#8390a4}.row-actions{display:grid;gap:5px;min-width:100px}.text-button{padding:0;border:0;color:#3f59c7;background:transparent;font-size:12px;font-weight:700;text-align:left}.text-button.danger,.warning-text{color:#b74754}.lookup-form{display:flex;gap:10px;max-width:560px;margin-top:16px}.lookup-form input{flex:1}.target-confirm{display:flex;align-items:center;gap:10px;margin-bottom:18px;padding:14px;border-radius:12px;background:#eef2ff}.target-confirm span,.target-confirm small{color:#75839a;font-size:12px}.target-confirm strong{color:#263650}.target-confirm em{margin-left:auto;color:#765600;font-size:11px;font-style:normal}.result-card{overflow:hidden;margin-bottom:22px;border:1px solid #dfe7ee;border-radius:18px;background:#fff;box-shadow:0 16px 40px rgba(25,55,75,.06)}.result-hero{display:flex;align-items:center;justify-content:space-between;gap:18px;padding:24px;color:#fff;background:linear-gradient(120deg,#157d6a,#2bad92)}.result-hero h2{margin:4px 0}.result-hero .eyebrow,.result-hero span{color:rgba(255,255,255,.72)}.total-score{text-align:right}.total-score small{display:block;opacity:.72}.total-score strong{font-size:38px}.total-score span{margin-left:4px}.source-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:1px;background:#e9edf2}.source-grid article{padding:17px;background:#fff;text-align:center}.source-grid small{display:block;color:#8390a4}.source-grid strong{display:block;margin-top:4px;font-size:21px}.source-grid .contribution{display:block;margin-top:5px;color:#8390a4;font-size:11px}.dimension-result-grid{display:grid;grid-template-columns:repeat(2,1fr);gap:12px;padding:20px}.dimension-result-grid article{padding:14px;border:1px solid #e7ebf2;border-radius:12px}.dimension-result-grid article>div:first-child{display:flex;justify-content:space-between}.dimension-result-grid small{color:#8290a3}.progress-track{height:7px;margin:10px 0;border-radius:999px;background:#edf1f5}.progress-track i{display:block;height:100%;border-radius:inherit;background:linear-gradient(90deg,#4770df,#2bb89c)}.feedback-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;padding:0 20px 20px}.feedback-grid article{padding:16px;border-radius:12px;background:#f7f9fc}.feedback-grid h3{margin:0 0 9px;font-size:14px}.feedback-grid p{margin:6px 0;color:#56657a;font-size:12px;line-height:1.7}.review-box{padding:18px 20px;border-top:1px solid #edf0f5;background:#fbfcfe}.review-box form{display:grid;grid-template-columns:1fr auto;gap:10px}.review-box form label{grid-column:1/-1;font-size:12px;font-weight:700}.review-box textarea{min-height:70px}.empty-state{text-align:center;padding:45px}.empty-state h3{margin:0 0 8px}.empty-state p{color:#7b899e}.danger:disabled{opacity:.4}@media(max-width:1050px){.stat-grid{grid-template-columns:repeat(3,1fr)}.dimension-row{grid-template-columns:1fr 1fr}.feedback-grid{grid-template-columns:1fr}}@media(max-width:760px){.page-heading,.section-title{align-items:flex-start;flex-direction:column}.cycle-picker{grid-template-columns:1fr}.weight-grid,.stat-grid,.score-form-grid,.dimension-result-grid,.source-grid{grid-template-columns:1fr}.dimension-row{grid-template-columns:1fr}.lookup-form{flex-direction:column}.result-hero{align-items:flex-start}.feedback-grid{padding:0 14px 14px}.dimension-result-grid{padding:14px}.review-box form{grid-template-columns:1fr}.table-wrap{overflow:auto}}
.review-alert{display:block;max-width:180px;margin-top:6px;color:#805d00!important}
.text-button.warning-action{color:#946200}
.incomplete-notice{display:grid;gap:4px;padding:14px 20px;color:#765600;background:#fff4d8}
.incomplete-notice span{font-size:12px}
</style>

<style scoped>
.evaluation-form { scroll-margin-top: 92px; }
.score-presets { display: flex; align-items: center; gap: 8px; margin: 0 0 14px; }
.score-presets span { color: #59677d; font-size: 12px; font-weight: 700; }
.quick-score-field input[type='number']:last-child { grid-column: 2; }
.dimension-comment { grid-column: 1 / -1; }
.comment-toggle { margin-bottom: 12px; }
.batch-form{border-top-color:#168b78}.overwrite-check{display:flex;align-items:center;gap:8px;margin:14px 0;color:#4f5f73;font-size:12px;font-weight:700}.overwrite-check input{width:16px;height:16px}.batch-preview{margin:15px 0;padding:15px;border:1px solid #cae8df;border-radius:12px;background:#f1fbf7}.batch-preview>strong{color:#126b5d}.batch-preview>div{display:flex;flex-wrap:wrap;gap:8px 18px;margin-top:9px;color:#45566c;font-size:12px}.batch-preview ul{margin:10px 0 0;padding-left:18px;color:#7b5960;font-size:11px}.batch-toolbar{align-items:center;flex-wrap:wrap}.batch-toolbar>span{color:#7d899a;font-size:12px}
.rule-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;padding:14px;border:1px solid #e7ebf2;border-radius:12px;background:#f8fafd}
.rule-check{grid-column:1/-1;display:flex;align-items:center;gap:8px;color:#4f5f73;font-size:12px;font-weight:700}
.rule-check input{width:16px;height:16px}
.dimension-block{padding-bottom:10px;border-bottom:1px dashed #e6ebf2}
.dimension-block:last-child{padding-bottom:0;border-bottom:0}
.metric-chips{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin-top:8px}
.metric-label{color:#6d7b90;font-size:11px;font-weight:700}
.metric-chip{display:inline-flex;align-items:center;gap:4px;padding:3px 8px;border:1px solid #dce3ee;border-radius:999px;background:#fff;color:#59677d;font-size:11px;cursor:pointer}
.metric-chip.active{border-color:#4d65dc;background:#eef2ff;color:#3048a5;font-weight:700}
.metric-chip input{width:12px;height:12px;margin:0}
.status-archived{color:#5c6574;background:#e6e9ef}
.evidence-panel{margin-bottom:16px;padding:14px 16px;border:1px solid #dbe6f5;border-radius:12px;background:#f5f9ff;display:grid;gap:10px}
.evidence-head{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
.evidence-head small,.evidence-note{color:#69788e;font-size:11px}
.evidence-modules{display:flex;flex-wrap:wrap;gap:6px}
.evidence-metrics{display:grid;grid-template-columns:repeat(auto-fill,minmax(130px,1fr));gap:8px}
.evidence-metrics article{padding:8px 10px;border:1px solid #e3ebf6;border-radius:8px;background:#fff}
.evidence-metrics small{display:block;color:#78869a;font-size:11px}
.evidence-metrics strong{font-size:16px;color:#23304a}
.evidence-adjustments{font-size:12px;color:#556478}
.evidence-adjustments ul{margin:4px 0 0;padding-left:18px}
.inspect-panel{border-top:3px solid #2b8a78}
.peer-inspect-list,.version-list{display:grid;gap:10px}
.peer-inspect-card,.version-card{padding:12px 14px;border:1px solid #e5eaf2;border-radius:10px;background:#fafbfe;display:grid;gap:8px}
.peer-inspect-card.invalid{border-color:#f0c4ca;background:#fff8f9}
.peer-inspect-head{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap}
.peer-score-chips{display:flex;flex-wrap:wrap;gap:8px 14px;font-size:12px;color:#46556b}
.peer-score-chips em{font-style:normal;color:#7c8a9e}
.peer-comment{margin:0;font-size:12px;color:#4a586d}
.hero-link{margin-left:10px;padding:2px 8px;border:1px solid rgba(255,255,255,.45);border-radius:999px;background:rgba(255,255,255,.14);color:#fff;font-size:11px;cursor:pointer}
@media(max-width:760px){.rule-grid{grid-template-columns:1fr}.batch-toolbar{align-items:stretch;width:100%}.batch-toolbar .button{width:100%}}
</style>
