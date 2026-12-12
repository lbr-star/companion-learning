<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import QrcodeVue from 'qrcode.vue'
import AppIcon from '../components/AppIcon.vue'
import AppShell from '../components/AppShell.vue'
import { studentLocale } from '../i18n/studentLocale'
import { ApiError } from '../api/client'
import {
  attendanceApi,
  type AttendancePayload,
  type AttendanceQr,
  type AttendanceRoster,
  type AttendanceSession,
  type AttendanceStatus,
} from '../api/attendance'
import { learningApi, type Course, type KnowledgePoint } from '../api/learning'
import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()
const sessions = ref<AttendanceSession[]>([])
const courses = ref<Course[]>([])
const coursePoints = ref<KnowledgePoint[]>([])
const loading = ref(true)
const saving = ref(false)
const message = ref('')
const errorMessage = ref('')
const statusFilter = ref('')
const showForm = ref(false)
const editingId = ref<number | null>(null)
const selected = ref<AttendanceSession | null>(null)
const roster = ref<AttendanceRoster | null>(null)
const leaveTarget = ref<AttendanceSession | null>(null)
const leaveReason = ref('')
const drafts = reactive<Record<number, { status: AttendanceStatus; note: string }>>({})
const classroom = ref<AttendanceSession | null>(null)
const classroomQr = ref<AttendanceQr | null>(null)
const classroomRoster = ref<AttendanceRoster | null>(null)
const qrSeconds = ref(0)
let classroomTimer: ReturnType<typeof window.setInterval> | null = null

const isManager = computed(() => auth.user?.role === 'admin' || auth.user?.role === 'teacher')
const selectedCourse = computed(() => courses.value.find((item) => item.id === form.course) ?? null)
const form = reactive({
  course: 0,
  learning_class: 0,
  title: '',
  starts_at: '',
  ends_at: '',
  grace_minutes: 15,
  knowledge_point_ids: [] as number[],
  care_message: '',
  status: 'draft' as AttendancePayload['status'],
})

const statusText: Record<string, string> = {
  draft: '草稿', open: '签到中', closed: '已结束',
  present: '出勤', late: '迟到', leave: '请假', absent: '缺勤',
  pending: '待审核', approved: '已批准', rejected: '已驳回',
}

function errorText(error: unknown) {
  if (!(error instanceof ApiError)) return '操作失败，请稍后重试'
  const detail = Object.values(error.details)[0]
  return Array.isArray(detail) ? String(detail[0]) : error.message
}

function dateText(value: string | null) {
  return value ? new Date(value).toLocaleString(studentLocale.value, { hour12: false }) : '—'
}

function toLocalInput(value: string) {
  const date = new Date(value)
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000)
  return local.toISOString().slice(0, 16)
}

function freshTimes() {
  const start = new Date()
  start.setSeconds(0, 0)
  const end = new Date(start.getTime() + 45 * 60_000)
  return { starts_at: toLocalInput(start.toISOString()), ends_at: toLocalInput(end.toISOString()) }
}

async function load() {
  loading.value = true
  errorMessage.value = ''
  try {
    sessions.value = (await attendanceApi.sessions(statusFilter.value)).items
    if (isManager.value && !courses.value.length) courses.value = (await learningApi.courses()).items
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    loading.value = false
  }
}

function newSession() {
  const course = courses.value[0]
  Object.assign(form, {
    course: course?.id ?? 0,
    learning_class: course?.classes[0]?.id ?? 0,
    title: '', grace_minutes: 15, knowledge_point_ids: [], care_message: '',
    status: 'draft', ...freshTimes(),
  })
  void loadKnowledgePoints(form.course)
  editingId.value = null
  showForm.value = true
  selected.value = null
  roster.value = null
}

function editSession(item: AttendanceSession) {
  Object.assign(form, {
    course: item.course_id,
    learning_class: item.learning_class_id,
    title: item.title,
    starts_at: toLocalInput(item.starts_at),
    ends_at: toLocalInput(item.ends_at),
    grace_minutes: item.grace_minutes,
    knowledge_point_ids: item.knowledge_points.map((point) => point.id),
    care_message: item.care_message,
    status: item.status,
  })
  void loadKnowledgePoints(item.course_id)
  editingId.value = item.id
  showForm.value = true
  selected.value = null
  roster.value = null
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

async function loadKnowledgePoints(courseId: number) {
  if (!courseId) {
    coursePoints.value = []
    return
  }
  try {
    const response = await learningApi.knowledgePoints(courseId)
    coursePoints.value = response.items.filter((point) => point.is_published)
  } catch (error) {
    errorMessage.value = errorText(error)
  }
}

function courseChanged() {
  form.learning_class = selectedCourse.value?.classes[0]?.id ?? 0
  form.knowledge_point_ids = []
  void loadKnowledgePoints(form.course)
}

async function saveSession() {
  saving.value = true
  errorMessage.value = ''
  try {
    const payload: AttendancePayload = {
      course: form.course,
      learning_class: form.learning_class,
      title: form.title.trim(),
      starts_at: new Date(form.starts_at).toISOString(),
      ends_at: new Date(form.ends_at).toISOString(),
      grace_minutes: form.grace_minutes,
      knowledge_point_ids: form.knowledge_point_ids,
      care_message: form.care_message.trim(),
      status: form.status,
    }
    if (editingId.value) await attendanceApi.update(editingId.value, payload)
    else await attendanceApi.create(payload)
    message.value = editingId.value ? '考勤场次已更新' : '考勤场次已创建'
    showForm.value = false
    await load()
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

async function closeSession(item: AttendanceSession) {
  if (!window.confirm(`确定结束“${item.title}”吗？未签到学生将自动记为缺勤。`)) return
  try {
    await attendanceApi.close(item.id)
    if (classroom.value?.id === item.id) stopClassroom()
    message.value = '考勤已结束，未签到学生已完成缺勤结算'
    await load()
  } catch (error) {
    errorMessage.value = errorText(error)
  }
}

async function refreshClassroom() {
  if (!classroom.value || document.hidden) return
  try {
    const [qr, nextRoster] = await Promise.all([
      attendanceApi.qr(classroom.value.id),
      attendanceApi.roster(classroom.value.id),
    ])
    classroomQr.value = qr
    classroomRoster.value = nextRoster
    qrSeconds.value = Math.max(0, Math.ceil((new Date(qr.expires_at).getTime() - Date.now()) / 1000))
  } catch (error) {
    errorMessage.value = errorText(error)
  }
}

function beginClassroomPolling() {
  if (classroomTimer) window.clearInterval(classroomTimer)
  classroomTimer = window.setInterval(() => {
    if (document.hidden) return
    if (classroomQr.value) {
      qrSeconds.value = Math.max(0, Math.ceil(
        (new Date(classroomQr.value.expires_at).getTime() - Date.now()) / 1000,
      ))
    }
    if (!classroomQr.value || qrSeconds.value <= 4) void refreshClassroom()
  }, 1000)
}

async function openClassroom(item: AttendanceSession) {
  saving.value = true
  errorMessage.value = ''
  try {
    const active = item.status === 'draft' ? await attendanceApi.start(item.id) : item
    classroom.value = active
    await refreshClassroom()
    beginClassroomPolling()
    if (item.status === 'draft') {
      message.value = '已开始上课，学生可用小程序扫码签到'
      await load()
    }
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

function stopClassroom() {
  if (classroomTimer) window.clearInterval(classroomTimer)
  classroomTimer = null
  classroom.value = null
  classroomQr.value = null
  classroomRoster.value = null
}

function visibilityChanged() {
  if (!document.hidden && classroom.value) void refreshClassroom()
}

async function openRoster(item: AttendanceSession) {
  selected.value = item
  showForm.value = false
  errorMessage.value = ''
  try {
    roster.value = await attendanceApi.roster(item.id)
    for (const row of roster.value.items) {
      drafts[row.student_id] = {
        status: row.record?.status ?? 'absent',
        note: row.record?.note ?? '',
      }
    }
  } catch (error) {
    errorMessage.value = errorText(error)
  }
}

async function saveRecord(studentId: number) {
  if (!selected.value) return
  saving.value = true
  try {
    const draft = drafts[studentId]
    await attendanceApi.mark(selected.value.id, studentId, draft.status, draft.note)
    message.value = '考勤记录已保存'
    await openRoster(selected.value)
    await load()
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

async function reviewLeave(leaveId: number, status: 'approved' | 'rejected') {
  if (!selected.value) return
  saving.value = true
  try {
    await attendanceApi.reviewLeave(leaveId, status)
    message.value = status === 'approved' ? '请假已批准' : '请假已驳回'
    await openRoster(selected.value)
    await load()
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

async function checkIn(item: AttendanceSession) {
  saving.value = true
  try {
    const record = await attendanceApi.checkIn(item.id)
    message.value = `签到成功：${record.status_label}`
    await load()
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

function openLeave(item: AttendanceSession) {
  leaveTarget.value = item
  leaveReason.value = item.my_leave?.status === 'rejected' ? item.my_leave.reason : ''
  errorMessage.value = ''
}

async function submitLeave() {
  if (!leaveTarget.value) return
  saving.value = true
  try {
    await attendanceApi.requestLeave(leaveTarget.value.id, leaveReason.value)
    message.value = '请假申请已提交，等待教师审核'
    leaveTarget.value = null
    leaveReason.value = ''
    await load()
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

onMounted(() => {
  void load()
  document.addEventListener('visibilitychange', visibilityChanged)
})
onUnmounted(() => {
  stopClassroom()
  document.removeEventListener('visibilitychange', visibilityChanged)
})
</script>

<template>
  <AppShell :title="isManager ? '考勤管理' : '我的考勤'" :subtitle="isManager ? '创建考勤、处理请假并完成出勤结算' : '按时签到、申请请假并查看考勤结果'">
    <header class="page-heading">
      <div><p class="eyebrow">课堂到课闭环</p><h1 class="page-title">{{ isManager ? '考勤管理' : '我的考勤' }}</h1><p class="muted">{{ isManager ? '从开放签到到缺勤结算，每一条记录都保留来源。' : '查看当前签到窗口、个人记录和请假审核结果。' }}</p></div>
      <button v-if="isManager" class="button primary" @click="newSession"><AppIcon name="attendance" :size="17" /> 新建考勤</button>
    </header>
    <p v-if="message" class="success" role="status">{{ message }}</p>
    <p v-if="errorMessage" class="notice" role="alert">{{ errorMessage }}</p>

    <form v-if="isManager && showForm" class="card panel form-grid" @submit.prevent="saveSession">
      <div class="form-field"><label>课程</label><select v-model.number="form.course" required @change="courseChanged"><option :value="0" disabled>请选择课程</option><option v-for="course in courses" :key="course.id" :value="course.id">{{ course.name }}</option></select></div>
      <div class="form-field"><label>考勤班级</label><select v-model.number="form.learning_class" required><option :value="0" disabled>请选择班级</option><option v-for="item in selectedCourse?.classes ?? []" :key="item.id" :value="item.id">{{ item.name }}</option></select></div>
      <div class="form-field full"><label>考勤标题</label><input v-model="form.title" maxlength="160" placeholder="例如：第三周 Python 课堂考勤" required /></div>
      <div class="form-field"><label>开始时间</label><input v-model="form.starts_at" type="datetime-local" required /></div>
      <div class="form-field"><label>结束时间</label><input v-model="form.ends_at" type="datetime-local" required /></div>
      <div class="form-field"><label>迟到宽限（分钟）</label><input v-model.number="form.grace_minutes" type="number" min="0" max="120" required /></div>
      <div class="form-field"><label>状态</label><select v-model="form.status"><option value="draft">保存草稿</option><option value="open">开放签到</option></select></div>
      <div class="form-field full"><label>本节课三级知识点</label><div v-if="coursePoints.length" class="point-picker"><label v-for="point in coursePoints" :key="point.id"><input v-model="form.knowledge_point_ids" type="checkbox" :value="point.id" /><span>{{ point.code }} · {{ point.title }}</span></label></div><p v-else class="field-hint">当前课程暂无已发布的三级知识点。</p></div>
      <div class="form-field full"><label>迟到关怀内容</label><textarea v-model="form.care_message" rows="4" maxlength="2000" placeholder="例如：别着急，先查看下方知识点摘要，课后如果有疑问可以继续问小叮当。" /><p class="field-hint">学生迟到签到后，将立即在网站和小程序收到这段内容以及所选知识点。</p></div>
      <div class="actions form-field full"><button class="button primary" :disabled="saving">{{ saving ? '保存中…' : '保存考勤' }}</button><button class="button ghost" type="button" @click="showForm = false">取消</button></div>
    </form>

    <section v-if="isManager && selected && roster" class="card roster-panel">
      <header class="roster-head"><div><p class="eyebrow">实时点名册</p><h2>{{ selected.title }}</h2><p>{{ selected.learning_class_name }} · {{ dateText(selected.starts_at) }}</p></div><button class="button ghost" @click="selected = null; roster = null">返回列表</button></header>
      <div class="roster-stats"><span><strong>{{ roster.present_count }}</strong>出勤</span><span><strong>{{ roster.late_count }}</strong>迟到</span><span><strong>{{ roster.leave_count }}</strong>请假</span><span><strong>{{ roster.absent_count }}</strong>缺勤</span><span><strong>{{ roster.pending_count }}</strong>未记录</span></div>
      <div class="table-wrap"><table class="data-table"><thead><tr><th>学生</th><th>当前记录</th><th>请假申请</th><th>教师补记</th><th>操作</th></tr></thead><tbody>
        <tr v-for="row in roster.items" :key="row.student_id"><td><strong>{{ row.student_name }}</strong><br /><small>{{ row.student_number }}</small></td><td><span v-if="row.record" class="attendance-badge" :class="row.record.status">{{ row.record.status_label }}</span><small v-if="row.record"><br />{{ row.record.source_label }} · {{ dateText(row.record.checked_at || row.record.updated_at) }}</small><span v-else class="muted">尚未记录</span></td><td><div v-if="row.leave_request" class="leave-cell"><span class="status" :class="{ off: row.leave_request.status !== 'pending' }">{{ row.leave_request.status_label }}</span><p>{{ row.leave_request.reason }}</p><div v-if="row.leave_request.status === 'pending' && selected.status !== 'closed'" class="actions"><button class="mini approve" :disabled="saving" @click="reviewLeave(row.leave_request.id, 'approved')">批准</button><button class="mini reject" :disabled="saving" @click="reviewLeave(row.leave_request.id, 'rejected')">驳回</button></div></div><span v-else>—</span></td><td><select v-model="drafts[row.student_id].status"><option value="present">出勤</option><option value="late">迟到</option><option value="leave">请假</option><option value="absent">缺勤</option></select><input v-model="drafts[row.student_id].note" placeholder="备注（可选）" /></td><td><button class="button primary compact" :disabled="saving" @click="saveRecord(row.student_id)">保存</button></td></tr>
        <tr v-if="!roster.items.length"><td colspan="5" class="muted">班级中暂无在读学生。</td></tr>
      </tbody></table></div>
    </section>

    <section v-if="!selected" class="attendance-list">
      <div class="filter-bar"><div><strong>{{ isManager ? '考勤场次' : '待办与记录' }}</strong><span>共 {{ sessions.length }} 条</span></div><select v-model="statusFilter" @change="load"><option value="">全部状态</option><option value="draft">草稿</option><option value="open">签到中</option><option value="closed">已结束</option></select></div>
      <p v-if="loading" class="card panel muted">正在加载考勤数据…</p>
      <article v-for="item in sessions" v-else :key="item.id" class="attendance-card">
        <div class="session-date"><strong>{{ new Date(item.starts_at).getDate().toString().padStart(2, '0') }}</strong><span>{{ new Date(item.starts_at).toLocaleDateString(studentLocale, { month: 'short' }) }}</span></div>
        <div class="session-main"><div class="session-title"><span class="session-status" :class="item.status"><i />{{ statusText[item.status] }}</span><h2>{{ item.title }}</h2></div><p>{{ item.course_name }} · {{ item.learning_class_name }}</p><div class="session-meta"><span>开始 {{ dateText(item.starts_at) }}</span><span>结束 {{ dateText(item.ends_at) }}</span><span>迟到宽限 {{ item.grace_minutes }} 分钟</span></div><div v-if="isManager && item.knowledge_points.length" class="session-points"><span v-for="point in item.knowledge_points" :key="point.id">{{ point.code }} · {{ point.title }}</span></div></div>
        <div v-if="isManager" class="session-result"><div class="result-ring" :style="{ '--rate': `${item.student_count ? Math.round((item.present_count + item.late_count + item.leave_count) / item.student_count * 100) : 0}%` }"><strong>{{ item.student_count ? Math.round((item.present_count + item.late_count + item.leave_count) / item.student_count * 100) : 0 }}%</strong><small>已记录</small></div><p>{{ item.present_count }} 出勤 · {{ item.late_count }} 迟到 · {{ item.leave_count }} 请假 · {{ item.absent_count }} 缺勤</p><span v-if="item.pending_leave_count" class="pending-leave">{{ item.pending_leave_count }} 条请假待审</span></div>
        <div v-else class="student-result"><span v-if="item.my_record" class="attendance-badge large" :class="item.my_record.status">{{ item.my_record.status_label }}</span><span v-else-if="item.my_leave" class="status" :class="{ off: item.my_leave.status !== 'pending' }">请假{{ item.my_leave.status_label }}</span><span v-else class="muted">尚未签到</span><small v-if="item.my_record">{{ item.my_record.source_label }} · {{ dateText(item.my_record.checked_at || item.my_record.updated_at) }}</small><div v-if="item.my_record?.badge_award" class="care-outcome badge-award"><strong>🏅 {{ item.my_record.badge_award.title }}</strong><span>按时到课，继续保持！</span></div><div v-if="item.my_record?.care_delivery" class="care-outcome care-message"><strong>本节课关怀提醒</strong><p>{{ item.my_record.care_delivery.message }}</p><details v-for="point in item.my_record.care_delivery.knowledge_points_snapshot" :key="point.id"><summary>{{ point.code }} · {{ point.title }}</summary><p>{{ point.content || '请进入课程目录查看知识点详情。' }}</p></details></div></div>
        <div class="session-actions"><template v-if="isManager"><button v-if="item.status !== 'closed'" class="button primary compact" :disabled="saving" @click="openClassroom(item)">{{ item.status === 'draft' ? '开始上课' : '课堂二维码' }}</button><button class="button ghost compact" @click="openRoster(item)">点名册</button><button v-if="item.status !== 'closed'" class="button ghost compact" @click="editSession(item)">编辑</button><button v-if="item.status !== 'closed'" class="button danger compact" @click="closeSession(item)">结束考勤</button></template><template v-else><button v-if="item.can_check_in" class="button primary check-button" :disabled="saving" @click="checkIn(item)">立即签到</button><button v-if="!item.my_record && item.status !== 'closed' && item.my_leave?.status !== 'approved'" class="button ghost compact" @click="openLeave(item)">{{ item.my_leave?.status === 'rejected' ? '重新请假' : item.my_leave ? '修改请假' : '申请请假' }}</button></template></div>
      </article>
      <div v-if="!loading && !sessions.length" class="card empty-state"><AppIcon name="attendance" :size="32" /><h2>暂无考勤记录</h2><p>{{ isManager ? '创建第一个考勤场次并开放学生签到。' : '当前没有需要处理的考勤。' }}</p></div>
    </section>

    <div v-if="classroom" class="dialog-backdrop classroom-backdrop"><section class="classroom-panel card"><header><div><p class="eyebrow">课堂签到模式</p><h2>{{ classroom.title }}</h2><p class="muted">{{ classroom.learning_class_name }} · 二维码每 15 秒动态更新</p></div><button type="button" aria-label="关闭课堂模式" @click="stopClassroom">×</button></header><div class="classroom-content"><div class="qr-stage"><div v-if="classroomQr" class="qr-box"><QrcodeVue :value="classroomQr.qr_token" :size="280" level="M" /></div><p v-else>正在生成二维码…</p><strong>请使用“伴学小叮当”微信小程序扫码</strong><span>本码约 {{ qrSeconds }} 秒后刷新 · 截图转发会很快失效</span></div><div v-if="classroomRoster" class="live-summary"><p class="eyebrow">实时签到</p><strong>{{ classroomRoster.present_count + classroomRoster.late_count }} / {{ classroomRoster.student_count }}</strong><span>已签到</span><div><span>出勤 {{ classroomRoster.present_count }}</span><span>迟到 {{ classroomRoster.late_count }}</span><span>请假 {{ classroomRoster.leave_count }}</span><span>未记录 {{ classroomRoster.pending_count }}</span></div><button class="button ghost" @click="openRoster(classroom); stopClassroom()">打开点名册</button><button class="button danger" @click="closeSession(classroom)">结束考勤</button></div></div></section></div>

    <div v-if="leaveTarget" class="dialog-backdrop" @click.self="leaveTarget = null"><form class="dialog card" @submit.prevent="submitLeave"><header><div><p class="eyebrow">请假申请</p><h2>{{ leaveTarget.title }}</h2></div><button type="button" aria-label="关闭" @click="leaveTarget = null">×</button></header><p class="muted">{{ leaveTarget.course_name }} · {{ leaveTarget.learning_class_name }}</p><div class="form-field"><label>请假原因</label><textarea v-model="leaveReason" rows="5" maxlength="1000" required /></div><div class="actions"><button class="button primary" :disabled="saving">{{ saving ? '提交中…' : '提交申请' }}</button><button class="button ghost" type="button" @click="leaveTarget = null">取消</button></div></form></div>
  </AppShell>
</template>

<style scoped>
.page-heading{display:flex;align-items:end;justify-content:space-between;gap:20px;margin-bottom:26px}.page-heading .button{display:flex;align-items:center;gap:8px}.page-heading .muted{margin:0}.card{margin-bottom:20px}.filter-bar{display:flex;align-items:center;justify-content:space-between;margin-bottom:14px}.filter-bar>div{display:flex;align-items:baseline;gap:9px}.filter-bar span{color:#98a2b3;font-size:11px}.filter-bar select,.roster-panel select,.roster-panel input{border:1px solid #dce2ec;border-radius:9px;padding:8px 10px;background:#fff;color:#364258}.point-picker{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;padding:12px;border:1px solid #e1e6ef;border-radius:10px;background:#fafbfe}.point-picker label{display:flex;align-items:flex-start;gap:8px;padding:7px;border-radius:7px;color:#4e5c72;font-size:11px}.point-picker label:has(input:checked){color:#4055bd;background:#edf1ff}.field-hint{margin:6px 0 0;color:#929cad;font-size:10px}.form-field textarea{box-sizing:border-box;width:100%;border:1px solid #dce2ec;border-radius:9px;padding:10px;background:#fff;color:#364258;resize:vertical}.attendance-card{display:grid;grid-template-columns:72px minmax(260px,1fr) minmax(210px,.7fr) auto;align-items:center;gap:22px;margin-bottom:12px;padding:20px 22px;border:1px solid #e6eaf2;border-radius:16px;background:#fff;box-shadow:0 5px 18px rgba(30,41,82,.04);transition:.2s}.attendance-card:hover{transform:translateY(-2px);box-shadow:0 12px 28px rgba(30,41,82,.08)}.session-date{display:grid;place-items:center;align-content:center;width:58px;height:66px;border-radius:14px;color:#5269db;background:#eef1ff}.session-date strong{font-size:23px;line-height:1}.session-date span{margin-top:5px;font-size:10px}.session-title{display:flex;align-items:center;gap:10px}.session-title h2{margin:0;color:#202c43;font-size:16px}.session-main>p{margin:8px 0;color:#6f7d92;font-size:12px}.session-meta{display:flex;gap:13px;flex-wrap:wrap;color:#99a3b3;font-size:10px}.session-points{display:flex;flex-wrap:wrap;gap:5px;margin-top:8px}.session-points span{padding:4px 7px;border-radius:6px;color:#5063bd;background:#eef1ff;font-size:9px}.session-status{display:inline-flex;align-items:center;gap:5px;padding:4px 7px;border-radius:6px;color:#777f8e;background:#f0f2f5;font-size:9px;font-weight:700;white-space:nowrap}.session-status i{width:5px;height:5px;border-radius:50%;background:currentColor}.session-status.open{color:#137f68;background:#e8f8f2}.session-status.draft{color:#896a2d;background:#fff7df}.session-result{display:grid;grid-template-columns:58px 1fr;align-items:center;gap:11px}.session-result>p{margin:0;color:#7a879a;font-size:10px;line-height:1.6}.result-ring{--rate:0%;display:grid;place-items:center;align-content:center;width:58px;height:58px;border-radius:50%;background:radial-gradient(circle,#fff 57%,transparent 59%),conic-gradient(#6178e5 var(--rate),#edf0f5 0)}.result-ring strong{font-size:13px}.result-ring small{color:#98a2b3;font-size:7px}.pending-leave{grid-column:2;width:max-content;padding:3px 7px;border-radius:5px;color:#a36d17;background:#fff5db;font-size:9px}.session-actions{display:flex;justify-content:flex-end;gap:7px;flex-wrap:wrap;max-width:210px}.compact{min-height:34px;padding:7px 10px;font-size:11px}.student-result{display:grid;justify-items:start;gap:5px;min-width:240px}.student-result small{color:#929cac;font-size:10px}.attendance-badge{display:inline-block;padding:5px 9px;border-radius:999px;color:#166b55;background:#e8f8f2;font-size:10px;font-weight:800}.attendance-badge.late{color:#9a6519;background:#fff4d9}.attendance-badge.leave{color:#5269bd;background:#edf1ff}.attendance-badge.absent{color:#a23e4d;background:#fff0f2}.attendance-badge.large{padding:7px 12px;font-size:12px}.care-outcome{box-sizing:border-box;width:100%;margin-top:7px;padding:11px;border-radius:10px;font-size:10px;line-height:1.5}.care-outcome strong,.care-outcome span{display:block}.badge-award{color:#7a5710;background:linear-gradient(135deg,#fff7d6,#fffaf0);border:1px solid #f2df9c}.care-message{color:#365372;background:#edf7ff;border:1px solid #d4e9fa}.care-message p{margin:5px 0}.care-message details{margin-top:6px;padding-top:6px;border-top:1px solid #d7e8f4}.care-message summary{cursor:pointer;font-weight:700}.check-button{box-shadow:0 7px 16px rgba(47,84,235,.18)}.roster-panel{overflow:hidden}.roster-head{display:flex;align-items:flex-start;justify-content:space-between;padding:22px 24px 14px}.roster-head h2{margin:5px 0;font-size:20px}.roster-head p{margin:0;color:#7b8799;font-size:11px}.roster-stats{display:grid;grid-template-columns:repeat(5,1fr);gap:1px;margin:0 24px 18px;overflow:hidden;border:1px solid #e8ecf3;border-radius:12px;background:#e8ecf3}.roster-stats span{display:grid;gap:3px;padding:13px;background:#f8f9fc;color:#8b96a8;font-size:9px}.roster-stats strong{color:#263249;font-size:20px}.roster-panel .table-wrap{padding:0 24px 24px}.roster-panel td select,.roster-panel td input{display:block;width:150px}.roster-panel td input{margin-top:6px}.leave-cell{min-width:180px}.leave-cell p{max-width:240px;margin:7px 0;color:#5f6b7e;font-size:11px}.mini{border:0;border-radius:6px;padding:5px 8px;font-size:10px}.mini.approve{color:#176b55;background:#e8f8f2}.mini.reject{color:#9e3e4c;background:#fff0f2}.empty-state{display:grid;place-items:center;padding:60px;text-align:center;color:#8c96a8}.empty-state h2{margin:14px 0 5px;color:#344158;font-size:18px}.empty-state p{margin:0}.dialog-backdrop{position:fixed;inset:0;z-index:80;display:grid;place-items:center;padding:20px;background:rgba(13,22,43,.48);backdrop-filter:blur(4px)}.dialog{width:min(520px,100%);padding:24px}.dialog header{display:flex;align-items:flex-start;justify-content:space-between}.dialog h2{margin:5px 0 0}.dialog header button{border:0;color:#7c8798;background:transparent;font-size:24px}.dialog textarea{width:100%;border:1px solid #d9e0eb;border-radius:10px;padding:11px;resize:vertical}.dialog .actions{margin-top:18px}@media(max-width:1150px){.attendance-card{grid-template-columns:60px 1fr auto}.session-result{grid-column:2}.student-result{grid-column:2}.session-actions{grid-column:3;grid-row:1/span 2}}@media(max-width:720px){.page-heading,.roster-head{align-items:stretch;flex-direction:column}.attendance-card{grid-template-columns:52px 1fr;gap:14px;padding:17px}.session-result,.student-result,.session-actions{grid-column:1/-1}.session-actions{grid-row:auto;justify-content:stretch;max-width:none}.session-actions .button{flex:1}.point-picker{grid-template-columns:1fr}.roster-stats{grid-template-columns:repeat(2,1fr)}.roster-stats span:last-child{grid-column:span 2}.session-meta{display:grid;gap:4px}}
.classroom-backdrop{z-index:90;background:rgba(8,15,35,.78)}.classroom-panel{width:min(920px,96vw);padding:28px}.classroom-panel>header{display:flex;align-items:flex-start;justify-content:space-between}.classroom-panel>header h2{margin:5px 0;font-size:24px}.classroom-panel>header button{border:0;color:#7c8798;background:transparent;font-size:30px}.classroom-content{display:grid;grid-template-columns:minmax(360px,1fr) minmax(240px,.65fr);gap:28px;margin-top:20px}.qr-stage{display:grid;place-items:center;gap:12px;padding:28px;border-radius:18px;background:#f7f8fc;text-align:center}.qr-stage>span{color:#7f8a9d;font-size:11px}.qr-box{padding:18px;border-radius:12px;background:#fff;box-shadow:0 8px 28px rgba(35,48,92,.1)}.qr-box canvas{display:block}.live-summary{display:grid;align-content:center;gap:10px;padding:20px}.live-summary>strong{font-size:54px;line-height:1;color:#354dc3}.live-summary>span{color:#7f8a9d}.live-summary>div{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin:12px 0}.live-summary>div span{padding:10px;border-radius:8px;background:#f3f5fa;color:#5e6b80;font-size:11px}@media(max-width:720px){.classroom-content{grid-template-columns:1fr}.classroom-panel{padding:18px}.qr-stage{padding:18px}.qr-box canvas{max-width:64vw;height:auto!important}.live-summary>strong{font-size:38px}}
</style>
