<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import AppIcon from '../components/AppIcon.vue'
import AppShell from '../components/AppShell.vue'
import { studentLocale } from '../i18n/studentLocale'
import TrendChart, { type TrendSeries } from '../components/TrendChart.vue'
import { analyticsApi, type AnalyticsOverview, type ClassStudentLearning } from '../api/analytics'
import { learningApi, type Course, type LearningClass, type Paginated } from '../api/learning'
import { request } from '../api/client'
import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()
const data = ref<AnalyticsOverview | null>(null)
const classes = ref<LearningClass[]>([])
const courses = ref<Course[]>([])
const classId = ref(0)
const courseId = ref(0)
const studentId = ref(0)
const studentName = ref('')
const roster = ref<Paginated<ClassStudentLearning> | null>(null)
const rosterLoading = ref(false)
const rosterError = ref('')
const rosterSearch = ref('')
const appliedSearch = ref('')
const rosterAttention = ref(false)
const rosterMetric = ref('student_number')
const rosterDescending = ref(false)
const rosterPanel = ref<HTMLElement | null>(null)
let overviewRequest = 0
let rosterRequest = 0
const loading = ref(true)
const errorMessage = ref('')
const isManager = computed(() => auth.user?.role === 'admin' || auth.user?.role === 'teacher')
const personalProfile = computed(() => data.value?.personal_profile ?? null)
const evaluationSeries: TrendSeries[] = [
  { key: 'composite', label: '综合分', color: '#2f54eb', max: 100, suffix: '分' },
  { key: 'teacher', label: '教师评价', color: '#7651d2', max: 100, suffix: '分' },
  { key: 'peer', label: '学生互评', color: '#18a58d', max: 100, suffix: '分' },
  { key: 'ai', label: '小叮当评价', color: '#e49a32', max: 100, suffix: '分' },
]
const previewSeries: TrendSeries[] = [
  { key: 'completion_rate', label: '累计完成率', color: '#2f54eb', max: 100, suffix: '%' },
  { key: 'progress', label: '任务进度', color: '#18a58d', max: 100, suffix: '%' },
  { key: 'duration_minutes', label: '学习时长', color: '#7651d2', suffix: '分钟' },
]
const challengeSeries: TrendSeries[] = [
  { key: 'percentage', label: '挑战成绩', color: '#2f54eb', max: 100, suffix: '%' },
  { key: 'cumulative_stars', label: '累计星星', color: '#e49a32' },
  { key: 'cumulative_points', label: '累计积分', color: '#7651d2' },
]
const peerSeries: TrendSeries[] = [
  { key: 'score', label: '互评得分', color: '#18a58d', max: 100, suffix: '分' },
  { key: 'received_count', label: '收到互评', color: '#7651d2', suffix: '份' },
]
const filteredCourses = computed(() => classId.value
  ? courses.value.filter((course) => course.classes.some((item) => item.id === classId.value))
  : courses.value)
const metricCards = computed(() => data.value ? [
  { label: '作业完成率', value: data.value.summary.homework_completion_rate, available: data.value.modules.homework.expected_count > 0, icon: 'homework', tone: 'violet', hint: `${data.value.modules.homework.submitted_count}/${data.value.modules.homework.expected_count} 已提交` },
  { label: '练习通过率', value: data.value.summary.practice_pass_rate, available: data.value.modules.practice.participation_count > 0, icon: 'practice', tone: 'green', hint: `${data.value.modules.practice.passed_count} 次最新作答通过` },
  { label: '课堂出勤率', value: data.value.summary.attendance_rate, available: data.value.modules.attendance.record_count > 0, icon: 'attendance', tone: 'blue', hint: `${data.value.modules.attendance.session_count} 场考勤` },
  { label: '综合评价', value: data.value.summary.evaluation_average, available: data.value.modules.evaluation.record_count > 0, icon: 'evaluation', tone: 'amber', hint: `${data.value.modules.evaluation.record_count} 条评价` },
] : [])

function dateText(value: string) {
  return new Date(value).toLocaleString(studentLocale.value, { hour12: false })
}

function scoreTone(value: number) {
  if (value >= 85) return 'excellent'
  if (value >= 70) return 'good'
  if (value >= 60) return 'watch'
  return 'risk'
}

function displayScore(value: number, available: boolean) {
  return available ? `${value}%` : '—'
}

async function loadOverview() {
  const requestId = ++overviewRequest
  loading.value = true
  errorMessage.value = ''
  data.value = null
  try {
    const overview = await analyticsApi.overview({
      class_id: classId.value || undefined,
      course_id: courseId.value || undefined,
      student_id: studentId.value || undefined,
    })
    if (requestId === overviewRequest) data.value = overview
  } catch (error) {
    if (requestId === overviewRequest) errorMessage.value = error instanceof Error ? error.message : '学情数据加载失败，请稍后重试'
  } finally { if (requestId === overviewRequest) loading.value = false }
}

async function loadRoster(page = 1) {
  if (!isManager.value) return
  const requestId = ++rosterRequest
  rosterLoading.value = true
  rosterError.value = ''
  roster.value = null
  try {
    const result = await analyticsApi.students({
      class_id: classId.value || undefined, course_id: courseId.value || undefined,
      search: appliedSearch.value, attention_only: rosterAttention.value,
      ordering: `${rosterDescending.value ? '-' : ''}${rosterMetric.value}`, page,
    })
    if (requestId === rosterRequest) roster.value = result
  } catch (error) {
    if (requestId === rosterRequest) rosterError.value = error instanceof Error ? error.message : '全班学情加载失败'
  } finally { if (requestId === rosterRequest) rosterLoading.value = false }
}

async function refreshData() {
  await Promise.all([loadOverview(), isManager.value && !studentId.value ? loadRoster() : Promise.resolve()])
}

async function scopeChanged() {
  studentId.value = 0
  studentName.value = ''
  rosterSearch.value = ''
  appliedSearch.value = ''
  await refreshData()
}

async function classChanged() {
  if (courseId.value && !filteredCourses.value.some((item) => item.id === courseId.value)) courseId.value = 0
  await scopeChanged()
}

async function searchRoster() {
  appliedSearch.value = rosterSearch.value.trim()
  await loadRoster()
}

async function metricChanged() {
  rosterDescending.value = !['student_number', 'student_name'].includes(rosterMetric.value)
  await loadRoster()
}

async function openStudent(row: ClassStudentLearning) {
  studentId.value = row.student_id
  studentName.value = row.student_name
  await loadOverview()
}

async function returnToClass() {
  studentId.value = 0
  studentName.value = ''
  await loadOverview()
  await nextTick()
  rosterPanel.value?.scrollIntoView({ block: 'start' })
}

function optionalMetric(value: number | null, unit: string) {
  return value === null ? '—' : `${value.toFixed(1)}${unit}`
}

async function allFilterPages<T>(path: string) {
  const items: T[] = []
  let page = 1
  let pages = 1
  do {
    const result = await request<Paginated<T>>(`${path}?page_size=100&page=${page}`)
    items.push(...result.items)
    pages = result.pages
    page += 1
  } while (page <= pages)
  return items
}

async function initialize() {
  try {
    if (isManager.value) {
      const [classData, courseData] = await Promise.all([
        allFilterPages<LearningClass>('/classes/'), allFilterPages<Course>('/courses/'),
      ])
      classes.value = classData
      courses.value = courseData
    } else {
      const courseData = await learningApi.courses()
      courses.value = courseData.items
    }
    await refreshData()
  } catch (error) {
    loading.value = false
    errorMessage.value = error instanceof Error ? error.message : '筛选数据加载失败'
  }
}

onMounted(initialize)
</script>

<template>
  <AppShell title="学情分析" subtitle="汇总作业、练习、考勤与评价的真实学习数据">
    <section class="analytics-hero">
      <div><p class="eyebrow">LEARNING ANALYTICS</p><h2>{{ isManager ? '从数据看见每一位学生' : '看见自己的每一步成长' }}</h2><p>所有指标由当前账号权限范围内的业务记录实时计算。</p></div>
      <div class="hero-scope"><strong>{{ loading ? '计算中' : `${data?.summary.student_count ?? 0} 人 · ${data?.summary.course_count ?? 0} 门课` }}</strong><span>{{ data ? `更新于 ${dateText(data.generated_at)}` : '正在准备数据' }}</span></div>
    </section>

    <section class="card filter-bar" aria-label="学情筛选">
      <label v-if="isManager"><span>班级</span><select v-model.number="classId" @change="classChanged"><option :value="0">全部班级</option><option v-for="item in classes" :key="item.id" :value="item.id">{{ item.name }}</option></select></label>
      <label><span>课程</span><select v-model.number="courseId" @change="scopeChanged"><option :value="0">全部课程</option><option v-for="item in filteredCourses" :key="item.id" :value="item.id">{{ item.name }}</option></select></label>
      <span v-if="isManager && studentId" class="selected-student">{{ studentName }}的个人学情</span>
      <button v-if="isManager && studentId" type="button" class="button primary" @click="returnToClass">返回全班学情</button>
      <button class="button ghost" :disabled="loading || rosterLoading" @click="refreshData">{{ loading ? '统计中…' : '刷新数据' }}</button>
    </section>

    <p v-if="errorMessage" class="notice" role="alert">{{ errorMessage }}</p>

    <section v-if="data" class="metric-grid" aria-label="核心学情指标">
      <article v-for="item in metricCards" :key="item.label" class="metric-card">
        <div class="metric-icon" :class="item.tone"><AppIcon :name="item.icon" :size="20" /></div>
        <div class="metric-copy"><small>{{ item.label }}</small><strong>{{ item.available ? item.value.toFixed(1) : '—' }}<em v-if="item.available">%</em></strong><span>{{ item.hint }}</span></div>
        <div class="metric-track"><i v-if="item.available" :class="scoreTone(item.value)" :style="{ width: `${Math.min(item.value, 100)}%` }" /></div>
      </article>
    </section>

    <section v-if="isManager && !studentId" ref="rosterPanel" class="card class-roster" aria-labelledby="roster-heading">
      <header class="panel-heading">
        <div><h2 id="roster-heading">全班学生学情</h2><p>{{ classId ? classes.find((item) => item.id === classId)?.name : '全部授权班级' }}<template v-if="data"> · 全班 {{ data.summary.student_count }} 人</template></p></div>
        <span v-if="roster">当前筛选 {{ roster.count }} 人</span>
      </header>
      <div class="roster-toolbar">
        <form class="roster-search" @submit.prevent="searchRoster">
          <label for="roster-search">姓名或学号</label>
          <div><input id="roster-search" v-model="rosterSearch" type="search" maxlength="150" placeholder="搜索全班学生" /><button class="button ghost" :disabled="rosterLoading">搜索</button></div>
        </form>
        <label class="roster-sort">排序指标
          <select v-model="rosterMetric" @change="metricChanged">
            <option value="student_number">学号</option><option value="student_name">姓名</option>
            <option value="preview_completion_rate">预习完成率</option><option value="homework_completion_rate">作业完成率</option>
            <option value="practice_average_score">练习成绩</option><option value="challenge_average_score">闯关最佳成绩均分</option>
            <option value="challenge_completed_levels">通关数</option><option value="attendance_rate">出勤率</option>
            <option value="evaluation_average">综合评价</option><option value="risk_count">需关注项数</option>
          </select>
        </label>
        <label class="roster-sort">顺序
          <select v-model="rosterDescending" @change="loadRoster()"><option :value="false">升序</option><option :value="true">降序</option></select>
        </label>
        <label class="roster-attention"><input v-model="rosterAttention" type="checkbox" @change="loadRoster()" />只看需要关注</label>
      </div>
      <p class="roster-notes">练习成绩取每项练习最近一次提交的得分率均值。闯关成绩取每个任务、每关的最佳得分率均值，同分取最近一次。暂无成绩显示「—」。</p>
      <p v-if="rosterLoading" class="loading-panel" role="status">正在加载全班学情…</p>
      <div v-else-if="rosterError" class="roster-error" role="alert"><p>{{ rosterError }}</p><button class="button ghost" @click="loadRoster()">重新加载</button></div>
      <div v-else-if="roster" class="table-scroll">
        <table class="roster-table">
          <thead><tr><th scope="col">学生</th><th scope="col">班级</th><th scope="col">预习完成</th><th scope="col">作业完成率</th><th scope="col">练习成绩</th><th scope="col">闯关最佳均分</th><th scope="col">通关进度</th><th scope="col">出勤率</th><th scope="col">综合评价</th><th scope="col">需关注事项</th></tr></thead>
          <tbody>
            <tr v-for="row in roster.items" :key="row.student_id">
              <td><button type="button" class="student-detail-link" :aria-label="`查看${row.student_name}的个人学情`" @click="openStudent(row)">{{ row.student_name }}</button><small>{{ row.student_number || '暂无学号' }}</small></td>
              <td>{{ row.class_names.join('、') }}</td>
              <td>{{ optionalMetric(row.preview_completion_rate, '%') }}<small v-if="row.preview_task_count">{{ row.preview_completed_count }}/{{ row.preview_task_count }} 项</small></td>
              <td>{{ optionalMetric(row.homework_completion_rate, '%') }}</td>
              <td>{{ optionalMetric(row.practice_average_score, '%') }}</td>
              <td>{{ optionalMetric(row.challenge_average_score, '%') }}</td>
              <td>{{ row.challenge_level_count ? `${row.challenge_completed_levels}/${row.challenge_level_count} 关` : '—' }}</td>
              <td>{{ optionalMetric(row.attendance_rate, '%') }}</td>
              <td>{{ optionalMetric(row.evaluation_average, '分') }}</td>
              <td><ul v-if="row.concerns.length" class="student-concerns"><li v-for="concern in row.concerns" :key="concern">{{ concern }}</li></ul><span v-else class="no-concerns">暂无</span></td>
            </tr>
            <tr v-if="!roster.items.length"><td colspan="10" class="empty">当前筛选范围内没有符合条件的学生。</td></tr>
          </tbody>
        </table>
        <nav v-if="roster.pages > 1" class="roster-pages" aria-label="全班学情分页">
          <button class="button ghost" :disabled="roster.page <= 1" @click="loadRoster(roster.page - 1)">上一页</button>
          <span>第 {{ roster.page }}/{{ roster.pages }} 页 · 共 {{ roster.count }} 人</span>
          <button class="button ghost" :disabled="roster.page >= roster.pages" @click="loadRoster(roster.page + 1)">下一页</button>
        </nav>
      </div>
    </section>

    <template v-if="data">
      <section v-if="personalProfile" class="personal-profile">
        <header class="profile-heading"><div><p class="eyebrow">PERSONAL GROWTH</p><h2>{{ personalProfile.student.name }}的个人成长档案</h2><span>{{ personalProfile.student.student_number || '暂无学号' }} · 仅展示当前筛选范围内的数据</span></div><p>评价趋势仅使用已向学生发布的结果</p></header>
        <div class="personal-summary">
          <article><small>最新综合评价</small><strong>{{ personalProfile.summary.latest_composite_score ?? '—' }}<em v-if="personalProfile.summary.latest_composite_score !== null">分</em></strong><span v-if="personalProfile.summary.composite_change !== null" :class="personalProfile.summary.composite_change >= 0 ? 'up' : 'down'">较上期 {{ personalProfile.summary.composite_change >= 0 ? '+' : '' }}{{ personalProfile.summary.composite_change }}</span><span v-else>{{ personalProfile.summary.evaluation_cycle_count }} 个已发布周期</span></article>
          <article><small>预习完成</small><strong>{{ personalProfile.summary.preview_completion_rate.toFixed(1) }}<em>%</em></strong><span>{{ personalProfile.summary.preview_completed_count }}/{{ personalProfile.summary.preview_task_count }} 项 · {{ personalProfile.summary.preview_total_minutes }} 分钟</span></article>
          <article><small>闯关成长</small><strong>{{ personalProfile.summary.challenge_completed_levels }}<em>/{{ personalProfile.summary.challenge_level_count }} 关</em></strong><span>★ {{ personalProfile.summary.challenge_stars }} · {{ personalProfile.summary.challenge_points }} 积分</span></article>
          <article><small>学生互评</small><strong>{{ personalProfile.summary.peer_average ?? '—' }}<em v-if="personalProfile.summary.peer_average !== null">分</em></strong><span>收到 {{ personalProfile.summary.peer_received_count }} 份有效互评</span></article>
        </div>
        <div class="trend-grid">
          <article class="card trend-panel"><header><div><p class="eyebrow">EVALUATION</p><h3>综合评价分数趋势</h3></div><span>最近 {{ personalProfile.limits.evaluation_points }} 个周期</span></header><TrendChart :points="personalProfile.trends.evaluation" :series="evaluationSeries" empty-text="尚无已发布评价结果。" /></article>
          <article class="card trend-panel"><header><div><p class="eyebrow">PRESTUDY</p><h3>预习投入与完成趋势</h3></div><span>最近 {{ personalProfile.limits.activity_points }} 项</span></header><TrendChart :points="personalProfile.trends.prestudy" :series="previewSeries" empty-text="尚无预习记录。" /></article>
          <article class="card trend-panel"><header><div><p class="eyebrow">CHALLENGE</p><h3>闯关成绩与奖励趋势</h3></div><span>最近 {{ personalProfile.limits.activity_points }} 次</span></header><TrendChart :points="personalProfile.trends.challenge" :series="challengeSeries" empty-text="尚无闯关记录。" /></article>
          <article class="card trend-panel"><header><div><p class="eyebrow">PEER REVIEW</p><h3>学生互评趋势</h3></div><span>匿名汇总</span></header><TrendChart :points="personalProfile.trends.peer" :series="peerSeries" empty-text="尚无已发布的学生互评结果。" /></article>
        </div>
      </section>

      <section class="module-grid">
        <article class="card module-detail violet"><header><AppIcon name="homework" /><div><small>HOMEWORK</small><h3>作业完成</h3></div><strong>{{ displayScore(data.modules.homework.completion_rate, data.modules.homework.expected_count > 0) }}</strong></header><dl><div><dt>发布任务</dt><dd>{{ data.modules.homework.task_count }}</dd></div><div><dt>应交记录</dt><dd>{{ data.modules.homework.expected_count }}</dd></div><div><dt>已批改</dt><dd>{{ data.modules.homework.graded_count }}</dd></div><div><dt>平均得分</dt><dd>{{ displayScore(data.modules.homework.average_score, data.modules.homework.graded_count > 0) }}</dd></div></dl></article>
        <article class="card module-detail green"><header><AppIcon name="practice" /><div><small>PRACTICE</small><h3>练习掌握</h3></div><strong>{{ displayScore(data.modules.practice.pass_rate, data.modules.practice.participation_count > 0) }}</strong></header><dl><div><dt>练习任务</dt><dd>{{ data.modules.practice.task_count }}</dd></div><div><dt>参与人次</dt><dd>{{ data.modules.practice.participation_count }}</dd></div><div><dt>累计作答</dt><dd>{{ data.modules.practice.attempt_count }}</dd></div><div><dt>平均得分</dt><dd>{{ displayScore(data.modules.practice.average_score, data.modules.practice.participation_count > 0) }}</dd></div></dl></article>
        <article class="card module-detail blue"><header><AppIcon name="attendance" /><div><small>ATTENDANCE</small><h3>课堂出勤</h3></div><strong>{{ displayScore(data.modules.attendance.attendance_rate, data.modules.attendance.record_count > 0) }}</strong></header><dl><div><dt>正常出勤</dt><dd>{{ data.modules.attendance.present_count }}</dd></div><div><dt>迟到</dt><dd>{{ data.modules.attendance.late_count }}</dd></div><div><dt>请假</dt><dd>{{ data.modules.attendance.leave_count }}</dd></div><div><dt>缺勤</dt><dd>{{ data.modules.attendance.absent_count }}</dd></div></dl></article>
      </section>

      <section class="insight-layout">
        <article class="card course-panel">
          <header class="panel-heading"><div><p class="eyebrow">课程对比</p><h3>各课程学习表现</h3></div><span>{{ data.course_breakdown.length }} 门课程</span></header>
          <div class="table-scroll"><table><thead><tr><th>课程</th><th v-if="isManager">学生</th><th>作业</th><th>练习</th><th>考勤</th><th>评价</th></tr></thead><tbody><tr v-for="item in data.course_breakdown" :key="item.course_id"><td><strong>{{ item.course_name }}</strong><small>{{ item.course_code }}</small></td><td v-if="isManager">{{ item.student_count }} 人</td><td><span class="score" :class="item.homework_expected_count ? scoreTone(item.homework_completion_rate) : 'no-data'">{{ displayScore(item.homework_completion_rate, item.homework_expected_count > 0) }}</span></td><td><span class="score" :class="item.practice_participation_count ? scoreTone(item.practice_pass_rate) : 'no-data'">{{ displayScore(item.practice_pass_rate, item.practice_participation_count > 0) }}</span></td><td><span class="score" :class="item.attendance_record_count ? scoreTone(item.attendance_rate) : 'no-data'">{{ displayScore(item.attendance_rate, item.attendance_record_count > 0) }}</span></td><td><span class="score" :class="item.evaluation_record_count ? scoreTone(item.evaluation_average) : 'no-data'">{{ displayScore(item.evaluation_average, item.evaluation_record_count > 0) }}</span></td></tr><tr v-if="!data.course_breakdown.length"><td :colspan="isManager ? 6 : 5" class="empty">当前范围暂无课程数据</td></tr></tbody></table></div>
        </article>

        <article v-if="isManager" class="card attention-panel">
          <header class="panel-heading"><div><p class="eyebrow">学习预警</p><h3>需要关注的学生</h3></div><span>{{ data.attention_students.length }} 人</span></header>
          <ul><li v-for="item in data.attention_students" :key="item.student_id"><div class="student-avatar">{{ item.student_name.slice(0, 1) }}</div><div><strong>{{ item.student_name }}</strong><small>{{ item.student_number || '暂无学号' }}</small></div><span>{{ item.risk_count }} 项需关注</span><div class="mini-metrics"><em>作业 {{ displayScore(item.homework_completion_rate, item.homework_task_count > 0) }}</em><em>练习 {{ displayScore(item.practice_pass_rate, item.practice_task_count > 0) }}</em><em>考勤 {{ displayScore(item.attendance_rate, item.attendance_record_count > 0) }}</em></div></li><li v-if="!data.attention_students.length" class="empty-list">当前没有触发预警的学生</li></ul>
        </article>

        <article v-else class="card recommendation-panel">
          <header class="panel-heading"><div><p class="eyebrow">下一步</p><h3>个性化学习建议</h3></div></header>
          <ol><li v-for="(item, index) in data.recommendations" :key="item"><span>{{ index + 1 }}</span><p>{{ item }}</p></li></ol>
        </article>
      </section>

      <section class="card activity-panel">
        <header class="panel-heading"><div><p class="eyebrow">学习动态</p><h3>最近发生的学习行为</h3></div><span>最近 {{ data.recent_activity.length }} 条</span></header>
        <div class="activity-grid"><article v-for="item in data.recent_activity" :key="`${item.type}-${item.occurred_at}-${item.title}`"><div class="activity-icon" :class="item.type"><AppIcon :name="item.type" :size="17" /></div><div><strong>{{ item.title }}</strong><p>{{ isManager ? `${item.student_name} · ${item.detail}` : item.detail }}</p><small>{{ dateText(item.occurred_at) }}</small></div></article><p v-if="!data.recent_activity.length" class="empty">暂无学习动态，完成任务后数据会显示在这里。</p></div>
      </section>
    </template>
    <section v-else-if="loading" class="card loading-panel">正在汇总真实学习数据…</section>
  </AppShell>
</template>

<style scoped>
.class-roster { margin: 18px 0; scroll-margin-top: 100px; }
.class-roster h2 { margin: 0; font-size: 18px; }
.class-roster .panel-heading p { margin: 6px 0 0; color: #64748b; font-size: 12px; }
.roster-toolbar { display: flex; flex-wrap: wrap; align-items: end; gap: 12px; padding: 8px 20px; }
.roster-search, .roster-sort { display: grid; gap: 6px; font-size: 12px; color: #475569; }
.roster-search { flex: 1 1 260px; min-width: 200px; }
.roster-search > div { display: flex; gap: 8px; }
.roster-search input { min-width: 0; flex: 1; }
.roster-toolbar select, .roster-search input { min-height: 40px; padding: 8px 10px; border: 1px solid #cbd5e1; border-radius: 8px; background: #fff; color: #1e293b; }
.roster-attention { display: flex; align-items: center; gap: 8px; min-height: 40px; font-size: 12px; }
.roster-attention input { width: 16px; height: 16px; }
.roster-notes { margin: 8px 20px 16px; color: #64748b; font-size: 12px; line-height: 1.7; }
.roster-table { min-width: 1080px; }
.roster-table th, .roster-table td { font-size: 12px; }
.roster-table th { color: #475569; }
.roster-table td small { font-size: 11px; color: #64748b; }
.student-detail-link { padding: 4px 0; color: #304ac2; background: transparent; border: 0; text-align: left; font-size: 13px; font-weight: 700; cursor: pointer; }
.student-detail-link:hover { text-decoration: underline; }
.student-concerns { padding: 0 0 0 16px; margin: 0; color: #a13c42; line-height: 1.7; }
.no-concerns { color: #64748b; }
.roster-pages { display: flex; align-items: center; justify-content: flex-end; flex-wrap: wrap; gap: 12px; margin-top: 16px; font-size: 12px; }
.roster-error { padding: 0 20px 20px; color: #a13c42; }
.selected-student { align-self: center; font-size: 13px; }
@media (max-width: 720px) { .roster-toolbar { align-items: stretch; flex-direction: column; } .roster-pages { justify-content: center; } }
.analytics-hero{display:flex;align-items:center;justify-content:space-between;gap:24px;padding:28px 30px;border-radius:20px;color:#fff;background:radial-gradient(circle at 82% 12%,rgba(102,226,202,.25),transparent 28%),linear-gradient(125deg,#172554,#3047a8 56%,#5b3fbe);box-shadow:0 18px 42px rgba(35,54,130,.2)}.analytics-hero h2{margin:6px 0 8px;font-size:25px}.analytics-hero p{margin:0;color:rgba(255,255,255,.72)}.analytics-hero .eyebrow{color:#b9c7ff}.hero-scope{display:grid;gap:6px;min-width:210px;padding:14px 17px;border:1px solid rgba(255,255,255,.16);border-radius:14px;background:rgba(255,255,255,.08)}.hero-scope strong{font-size:15px}.hero-scope span{color:rgba(255,255,255,.62);font-size:10px}.filter-bar{display:flex;align-items:end;gap:12px;margin:18px 0;padding:15px 17px}.filter-bar label{display:grid;gap:5px;min-width:180px}.filter-bar label span{color:#7b8798;font-size:10px;font-weight:800}.filter-bar select{height:39px;padding:0 10px;border:1px solid #dce3ee;border-radius:9px;background:#fff}.filter-bar button{margin-left:auto}.metric-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin-bottom:16px}.metric-card{position:relative;overflow:hidden;display:grid;grid-template-columns:auto 1fr;gap:12px;padding:18px;border:1px solid #e7ebf3;border-radius:16px;background:#fff;box-shadow:0 5px 18px rgba(30,41,82,.04)}.metric-icon{display:grid;place-items:center;width:42px;height:42px;border-radius:13px}.metric-icon.violet{color:#7651d2;background:#f2ecff}.metric-icon.green{color:#188b72;background:#e8f8f3}.metric-icon.blue{color:#2f54eb;background:#edf1ff}.metric-icon.amber{color:#b8731e;background:#fff5df}.metric-copy{display:grid;gap:2px}.metric-copy small{color:#8a96aa}.metric-copy strong{font-size:25px}.metric-copy strong em{font-size:11px;font-style:normal}.metric-copy span{color:#96a0af;font-size:9px}.metric-track{grid-column:1/-1;height:4px;border-radius:99px;background:#eff2f6}.metric-track i{display:block;height:100%;border-radius:99px;transition:width .5s}.excellent{color:#188b72!important;background:#34b991!important}.good{color:#2f54eb!important;background:#6680ee!important}.watch{color:#a86717!important;background:#e9a847!important}.risk{color:#c53b4d!important;background:#e65e70!important}.module-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-bottom:16px}.module-detail{padding:18px}.module-detail header{display:flex;align-items:center;gap:10px}.module-detail header>svg{padding:9px;box-sizing:content-box;border-radius:12px}.module-detail.violet header>svg{color:#7651d2;background:#f2ecff}.module-detail.green header>svg{color:#188b72;background:#e8f8f3}.module-detail.blue header>svg{color:#2f54eb;background:#edf1ff}.module-detail header div{display:grid}.module-detail header small{color:#98a2b3;font-size:8px;letter-spacing:.12em}.module-detail h3{margin:2px 0;font-size:14px}.module-detail header>strong{margin-left:auto;font-size:21px}.module-detail dl{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin:15px 0 0}.module-detail dl div{padding:10px;border-radius:9px;background:#f7f8fb}.module-detail dt{color:#8b96a7;font-size:9px}.module-detail dd{margin:3px 0 0;font-size:13px;font-weight:800}.insight-layout{display:grid;grid-template-columns:minmax(0,1.7fr) minmax(280px,1fr);gap:16px;margin-bottom:16px}.course-panel,.attention-panel,.recommendation-panel,.activity-panel{overflow:hidden}.panel-heading{display:flex;align-items:center;justify-content:space-between;padding:18px 20px 12px}.panel-heading .eyebrow{margin:0;color:#6d7b91;font-size:9px;letter-spacing:.1em}.panel-heading h3{margin:4px 0 0;font-size:16px}.panel-heading>span{color:#98a2b3;font-size:10px}.table-scroll{overflow-x:auto;padding:0 20px 16px}table{width:100%;border-collapse:collapse;min-width:560px}th,td{text-align:left;padding:11px 8px;border-top:1px solid #edf0f5;font-size:11px}th{color:#8d98a8;font-size:9px}td strong,td small{display:block}td small{margin-top:3px;color:#98a2b3;font-size:9px}.score{display:inline-block;min-width:47px;padding:4px 7px;border-radius:999px;text-align:center;font-weight:800;background:#f0f2f6!important}.score.no-data{color:#98a2b3!important}.attention-panel ul{list-style:none;margin:0;padding:0 18px 16px}.attention-panel li{display:grid;grid-template-columns:auto 1fr auto;gap:9px;align-items:center;padding:11px 0;border-top:1px solid #edf0f5}.student-avatar{display:grid;place-items:center;width:34px;height:34px;border-radius:10px;color:#fff;background:linear-gradient(145deg,#5269db,#765bd2);font-weight:800}.attention-panel li>div:nth-child(2){display:grid}.attention-panel li small{color:#98a2b3;font-size:9px}.attention-panel li>span{padding:4px 7px;border-radius:999px;color:#b02f43;background:#fff0f2;font-size:9px;font-weight:800}.mini-metrics{grid-column:2/-1;display:flex;gap:6px;flex-wrap:wrap}.mini-metrics em{color:#778397;font-size:8px;font-style:normal}.recommendation-panel ol{list-style:none;margin:0;padding:4px 20px 20px}.recommendation-panel li{display:flex;align-items:flex-start;gap:10px;padding:11px 0;border-top:1px solid #edf0f5}.recommendation-panel li span{display:grid;place-items:center;flex:0 0 auto;width:24px;height:24px;border-radius:8px;color:#5269db;background:#edf1ff;font-size:10px;font-weight:800}.recommendation-panel p{margin:2px 0;color:#59677c;font-size:11px;line-height:1.6}.activity-panel{margin-bottom:24px}.activity-grid{display:grid;grid-template-columns:repeat(2,1fr);gap:0 24px;padding:0 20px 16px}.activity-grid article{display:flex;gap:11px;padding:13px 0;border-top:1px solid #edf0f5}.activity-icon{display:grid;place-items:center;flex:0 0 auto;width:35px;height:35px;border-radius:11px}.activity-icon.homework{color:#7651d2;background:#f2ecff}.activity-icon.practice{color:#188b72;background:#e8f8f3}.activity-icon.attendance{color:#2f54eb;background:#edf1ff}.activity-icon.evaluation{color:#b8731e;background:#fff5df}.activity-grid strong{font-size:11px}.activity-grid p{margin:4px 0;color:#788599;font-size:10px}.activity-grid small{color:#a0a9b7;font-size:8px}.empty,.empty-list,.loading-panel{padding:30px!important;text-align:center;color:#98a2b3;font-size:11px}.empty-list{display:block!important}.loading-panel{margin-top:18px}@media(max-width:1100px){.metric-grid{grid-template-columns:repeat(2,1fr)}.module-grid{grid-template-columns:1fr 1fr}.module-detail:last-child{grid-column:1/-1}.insight-layout{grid-template-columns:1fr}}@media(max-width:720px){.analytics-hero{align-items:flex-start;flex-direction:column;padding:23px}.hero-scope{width:100%;box-sizing:border-box}.filter-bar{align-items:stretch;flex-direction:column}.filter-bar label{min-width:0}.filter-bar button{margin-left:0}.metric-grid,.module-grid,.activity-grid{grid-template-columns:1fr}.module-detail:last-child{grid-column:auto}.metric-card{padding:15px}.insight-layout{display:block}.attention-panel,.recommendation-panel{margin-top:16px}}
.profile-heading{display:flex;align-items:flex-end;justify-content:space-between;gap:18px;margin:26px 0 14px}.profile-heading .eyebrow{margin:0}.profile-heading h2{margin:5px 0;font-size:21px}.profile-heading span,.profile-heading>p{margin:0;color:#8390a3;font-size:10px}.personal-summary{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:14px}.personal-summary article{display:grid;gap:5px;padding:17px;border:1px solid #e4e9f2;border-radius:15px;background:linear-gradient(145deg,#fff,#f8faff)}.personal-summary small,.personal-summary span{color:#8491a4;font-size:10px}.personal-summary strong{font-size:25px;color:#263650}.personal-summary em{margin-left:3px;font-size:11px;font-style:normal}.personal-summary .up{color:#16866d}.personal-summary .down{color:#c04557}.trend-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;margin-bottom:18px}.trend-panel{overflow:hidden}.trend-panel>header{display:flex;align-items:center;justify-content:space-between;padding:18px 20px 8px}.trend-panel>header .eyebrow{margin:0;font-size:9px}.trend-panel h3{margin:4px 0 0;font-size:15px}.trend-panel>header>span{color:#929dae;font-size:9px}.select-student-hint{display:flex;align-items:center;gap:13px;margin-bottom:16px;padding:18px;color:#5269db;background:#f7f9ff}.select-student-hint strong{color:#283650}.select-student-hint p{margin:4px 0 0;color:#718096;font-size:11px}@media(max-width:1000px){.personal-summary{grid-template-columns:repeat(2,1fr)}.trend-grid{grid-template-columns:1fr}}@media(max-width:720px){.profile-heading{align-items:flex-start;flex-direction:column}.personal-summary{grid-template-columns:1fr 1fr}.personal-summary article{padding:14px}.personal-summary strong{font-size:21px}}
</style>
