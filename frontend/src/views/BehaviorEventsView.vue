<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import AppIcon from '../components/AppIcon.vue'
import AppShell from '../components/AppShell.vue'
import { behaviorApi, type BehaviorEvent, type BehaviorFilters, type BehaviorOptions } from '../api/behaviors'
import { ApiError } from '../api/client'
import { learningApi, type Course, type KnowledgePoint } from '../api/learning'

const filters = reactive<BehaviorFilters>({
  actor_role: '', course_id: 0, class_id: 0, knowledge_point_id: 0,
  behavior_type: '', result_status: '', source_app: '', date_from: '', date_to: '', search: '',
})
const events = ref<BehaviorEvent[]>([])
const options = ref<BehaviorOptions>({ behavior_types: [], source_apps: [], result_statuses: [], export_fields: [], required_export_fields: [] })
const courses = ref<Course[]>([])
const points = ref<KnowledgePoint[]>([])
const page = ref(1)
const pages = ref(1)
const count = ref(0)
const loading = ref(false)
const exporting = ref(false)
const errorMessage = ref('')
const exportOpen = ref(false)
const selectedFields = ref<string[]>([])

function errorText(error: unknown) {
  return error instanceof ApiError || error instanceof Error ? error.message : '操作失败'
}

const selectedCourse = computed(() => courses.value.find((item) => item.id === filters.course_id))
const actorCounts = computed(() => ({
  student: events.value.filter((item) => item.actor_role === 'student').length,
  teacher: events.value.filter((item) => item.actor_role === 'teacher').length,
}))

function dateText(value: string) {
  return new Date(value).toLocaleString('zh-CN', { hour12: false })
}

function roleText(role: string) {
  return ({ student: '学生', teacher: '教师', admin: '管理员', system: '系统' } as Record<string, string>)[role] ?? role
}

function sourceText(source: string) {
  return ({
    attendance: '考勤', prestudy: '预习', practice: '练习', challenge: '闯关',
    homework: '作业', evaluation: '评价', courses: '课程', ai: 'AI 辅导',
  } as Record<string, string>)[source] ?? source
}

async function load(targetPage = 1) {
  loading.value = true
  errorMessage.value = ''
  try {
    const result = await behaviorApi.list(filters, targetPage)
    events.value = result.items
    page.value = result.page
    pages.value = result.pages
    count.value = result.count
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    loading.value = false
  }
}

async function courseChanged() {
  filters.class_id = 0
  filters.knowledge_point_id = 0
  points.value = []
  if (filters.course_id) {
    try { points.value = (await learningApi.knowledgePoints(filters.course_id)).items }
    catch (error) { errorMessage.value = errorText(error) }
  }
}

function setRole(role: string) {
  filters.actor_role = role
  void load(1)
}

function resetFilters() {
  Object.assign(filters, {
    actor_role: '', course_id: 0, class_id: 0, knowledge_point_id: 0,
    behavior_type: '', result_status: '', source_app: '', date_from: '', date_to: '', search: '',
  })
  points.value = []
  void load(1)
}

function choosePreset(preset: 'brief' | 'learning' | 'audit') {
  if (preset === 'brief') selectedFields.value = ['actor_name', 'actor_number', 'student_name', 'student_number', 'result_status']
  else if (preset === 'learning') selectedFields.value = [
    'student_name', 'student_number', 'course_name', 'class_name', 'knowledge_point_code',
    'knowledge_point_title', 'task_type', 'task_id', 'task_title', 'result_status',
    'result_summary', 'score', 'progress', 'badge_title', 'previous_event', 'origin_event',
  ]
  else selectedFields.value = options.value.export_fields.map((item) => item.value)
}

async function exportData() {
  exporting.value = true
  errorMessage.value = ''
  try { await behaviorApi.export(filters, selectedFields.value) }
  catch (error) { errorMessage.value = errorText(error) }
  finally { exporting.value = false }
}

onMounted(async () => {
  loading.value = true
  try {
    const [optionData, courseData] = await Promise.all([behaviorApi.options(), learningApi.courses()])
    options.value = optionData
    courses.value = courseData.items
    choosePreset('brief')
    await load()
  } catch (error) {
    errorMessage.value = errorText(error)
    loading.value = false
  }
})
</script>

<template>
  <AppShell title="行为关联中心" subtitle="查看教师与学生行为，按需筛选并选择字段导出">
    <header class="page-heading">
      <div><p class="eyebrow">LEARNING BEHAVIOR TRACE</p><h1 class="page-title">行为关联中心</h1><p class="muted">统一查看课程配置、教学操作与学生学习过程，导出时只包含你选择的信息。</p></div>
      <button class="button primary" @click="exportOpen = !exportOpen"><AppIcon name="download" :size="17" /> 自定义导出</button>
    </header>
    <p v-if="errorMessage" class="notice" role="alert">{{ errorMessage }}</p>

    <section class="overview-grid">
      <button :class="{ active: !filters.actor_role }" @click="setRole('')"><span>全部行为</span><strong>{{ count }}</strong><small>教师与学生完整事件</small></button>
      <button :class="{ active: filters.actor_role === 'student' }" @click="setRole('student')"><span>学生行为</span><strong>{{ actorCounts.student }}</strong><small>当前页学生事件</small></button>
      <button :class="{ active: filters.actor_role === 'teacher' }" @click="setRole('teacher')"><span>教师行为</span><strong>{{ actorCounts.teacher }}</strong><small>当前页教师事件</small></button>
    </section>

    <section v-if="exportOpen" class="card export-panel">
      <div class="export-heading"><div><h2>选择导出信息</h2><p>事件ID、发生时间、主体类型和行为类型为固定基础字段。</p></div><button class="close" aria-label="关闭导出设置" @click="exportOpen = false">×</button></div>
      <div class="preset-row"><button @click="choosePreset('brief')">简要名单</button><button @click="choosePreset('learning')">学习分析</button><button @click="choosePreset('audit')">完整审计</button></div>
      <div class="required-fields"><span v-for="field in options.required_export_fields" :key="field.value">✓ {{ field.label }}</span></div>
      <div class="field-grid"><label v-for="field in options.export_fields" :key="field.value"><input v-model="selectedFields" type="checkbox" :value="field.value" />{{ field.label }}</label></div>
      <div class="export-footer"><span>将导出当前筛选结果，共 {{ count }} 条，{{ selectedFields.length + options.required_export_fields.length }} 个字段</span><button class="button primary" :disabled="exporting" @click="exportData">{{ exporting ? '正在生成…' : '导出 Excel' }}</button></div>
    </section>

    <section class="card filter-panel">
      <div class="filter-grid">
        <label><span>主体类型</span><select v-model="filters.actor_role"><option value="">全部</option><option value="student">学生</option><option value="teacher">教师</option><option value="admin">管理员</option><option value="system">系统</option></select></label>
        <label><span>课程</span><select v-model.number="filters.course_id" @change="courseChanged"><option :value="0">全部课程</option><option v-for="item in courses" :key="item.id" :value="item.id">{{ item.name }}</option></select></label>
        <label><span>班级</span><select v-model.number="filters.class_id"><option :value="0">全部班级</option><option v-for="item in selectedCourse?.classes ?? []" :key="item.id" :value="item.id">{{ item.name }}</option></select></label>
        <label><span>三级知识点</span><select v-model.number="filters.knowledge_point_id" :disabled="!filters.course_id"><option :value="0">全部知识点</option><option v-for="item in points" :key="item.id" :value="item.id">{{ item.code }} · {{ item.title }}</option></select></label>
        <label><span>行为类型</span><select v-model="filters.behavior_type"><option value="">全部行为</option><option v-for="item in options.behavior_types" :key="item.value" :value="item.value">{{ item.label }}</option></select></label>
        <label><span>来源模块</span><select v-model="filters.source_app"><option value="">全部模块</option><option v-for="source in options.source_apps" :key="source" :value="source">{{ sourceText(source) }}</option></select></label>
        <label><span>结果状态</span><select v-model="filters.result_status"><option value="">全部结果</option><option v-for="item in options.result_statuses" :key="item.value" :value="item.value">{{ item.label }}</option></select></label>
        <label><span>开始日期</span><input v-model="filters.date_from" type="date" /></label>
        <label><span>结束日期</span><input v-model="filters.date_to" type="date" /></label>
        <label class="search"><span>姓名、学号、任务或结果</span><input v-model="filters.search" placeholder="输入关键词" @keyup.enter="load(1)" /></label>
      </div>
      <div class="filter-actions"><button class="button ghost" @click="resetFilters">清空条件</button><button class="button primary" @click="load(1)">查询行为</button></div>
    </section>

    <section class="card event-panel">
      <div class="panel-heading"><div><h2>行为事件</h2><p>共 {{ count }} 条；每条记录保留来源与关联事件。</p></div><span>{{ page }} / {{ pages }} 页</span></div>
      <p v-if="loading" class="loading muted">正在加载行为数据…</p>
      <div v-else class="table-wrap">
        <table class="data-table"><thead><tr><th>时间 / 事件</th><th>行为主体</th><th>课程关联</th><th>行为与结果</th><th>事件关联</th></tr></thead><tbody>
          <tr v-for="item in events" :key="item.id">
            <td><strong>{{ dateText(item.occurred_at) }}</strong><small class="event-code">{{ item.event_code }}</small></td>
            <td><span class="role-badge" :class="item.actor_role">{{ roleText(item.actor_role) }}</span><strong>{{ item.actor_name || '系统' }}</strong><small>{{ item.actor_number || (item.student_name && item.student_name !== item.actor_name ? `关联：${item.student_name}` : '') }}</small></td>
            <td><strong>{{ item.course_name || '未关联课程' }}</strong><small>{{ item.class_name || '—' }}</small><small v-if="item.knowledge_point_title">{{ item.knowledge_point_code }} · {{ item.knowledge_point_title }}</small></td>
            <td><strong>{{ item.behavior_label }}</strong><small>{{ item.task_title || item.task_id || '—' }}</small><span class="result" :class="item.result_status">{{ item.result_summary || item.result_status || '已记录' }}</span></td>
            <td><small v-if="item.origin_event_code">来源教师事件<br />{{ item.origin_event_code }}</small><small v-if="item.previous_event_code">上一学生行为<br />{{ item.previous_event_code }}</small><small v-if="!item.origin_event_code && !item.previous_event_code">首个关联事件</small></td>
          </tr>
          <tr v-if="!events.length"><td colspan="5" class="empty">当前筛选条件下没有行为记录。</td></tr>
        </tbody></table>
      </div>
      <div v-if="pages > 1" class="pagination"><button :disabled="page <= 1" @click="load(page - 1)">上一页</button><span>第 {{ page }} 页，共 {{ pages }} 页</span><button :disabled="page >= pages" @click="load(page + 1)">下一页</button></div>
    </section>
  </AppShell>
</template>

<style scoped>
.page-heading{display:flex;align-items:end;justify-content:space-between;gap:20px;margin-bottom:22px}.page-heading .muted{margin:0}.page-heading .button{display:flex;align-items:center;gap:8px}.overview-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-bottom:18px}.overview-grid button{display:grid;gap:5px;padding:18px;border:1px solid #e5e9f1;border-radius:15px;background:#fff;text-align:left}.overview-grid button.active{border-color:#8090e8;box-shadow:0 8px 22px rgba(66,83,178,.1)}.overview-grid span{color:#68758a;font-size:11px}.overview-grid strong{font-size:26px}.overview-grid small{color:#99a3b3}.filter-panel,.event-panel,.export-panel{padding:22px}.filter-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:13px}.filter-grid label{display:grid;gap:6px}.filter-grid label span{color:#67758a;font-size:11px;font-weight:700}.filter-grid select,.filter-grid input{min-width:0;border:1px solid #dce2ec;border-radius:9px;padding:9px 10px;background:#fff;color:#344158}.filter-grid .search{grid-column:span 2}.filter-actions{display:flex;justify-content:flex-end;gap:9px;margin-top:16px}.filter-actions .button{min-height:36px;padding:8px 14px}.export-heading,.export-footer,.panel-heading{display:flex;align-items:center;justify-content:space-between;gap:20px}.export-heading h2,.panel-heading h2{margin:0;font-size:17px}.export-heading p,.panel-heading p{margin:5px 0 0;color:#8a96a9;font-size:11px}.close{border:0;background:transparent;color:#8792a3;font-size:24px}.preset-row{display:flex;gap:8px;margin:18px 0 12px}.preset-row button{border:1px solid #dfe4ef;border-radius:8px;padding:7px 11px;color:#5162bf;background:#f3f5ff}.required-fields{display:flex;flex-wrap:wrap;gap:7px;margin-bottom:12px}.required-fields span{padding:5px 8px;border-radius:7px;color:#14745f;background:#eaf8f3;font-size:10px}.field-grid{display:grid;grid-template-columns:repeat(5,1fr);gap:8px;padding:14px;border-radius:12px;background:#f7f8fb}.field-grid label{display:flex;align-items:center;gap:6px;color:#4e5b70;font-size:11px}.export-footer{margin-top:16px;color:#7e899b;font-size:11px}.export-footer .button{min-height:36px;padding:8px 14px}.panel-heading>span{padding:6px 9px;border-radius:999px;color:#5969c9;background:#eef1ff;font-size:10px}.loading,.empty{padding:40px!important;text-align:center}.table-wrap{overflow:auto;margin-top:16px}.data-table{min-width:1040px}.data-table td{vertical-align:top}.data-table td>*{display:block;margin-bottom:5px}.data-table td strong{font-size:12px}.data-table td small{color:#8b96a8;font-size:10px;line-height:1.5}.event-code{max-width:150px;overflow:hidden;text-overflow:ellipsis}.role-badge{display:inline-block!important;width:max-content;padding:4px 7px;border-radius:6px;color:#5269bd;background:#edf1ff;font-size:9px!important;font-weight:800}.role-badge.student{color:#147862;background:#e8f8f2}.role-badge.admin{color:#7a4bb5;background:#f3edff}.role-badge.system{color:#707889;background:#eef0f3}.result{display:inline-block!important;max-width:260px;padding:5px 8px;border-radius:7px;color:#667386;background:#f2f4f8;font-size:10px}.result.passed,.result.completed,.result.published{color:#147862;background:#e8f8f2}.result.failed{color:#a44253;background:#fff0f2}.pagination{display:flex;align-items:center;justify-content:center;gap:12px;margin-top:20px}.pagination button{border:1px solid #dfe4ed;border-radius:8px;padding:7px 11px;background:#fff}.pagination span{color:#7d8899;font-size:11px}@media(max-width:900px){.filter-grid{grid-template-columns:repeat(2,1fr)}.field-grid{grid-template-columns:repeat(3,1fr)}}@media(max-width:620px){.page-heading,.export-footer{align-items:stretch;flex-direction:column}.overview-grid,.filter-grid{grid-template-columns:1fr}.filter-grid .search{grid-column:auto}.field-grid{grid-template-columns:repeat(2,1fr)}}
</style>

