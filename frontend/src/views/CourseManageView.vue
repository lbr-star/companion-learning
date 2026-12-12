<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import ManagementShell from '../components/ManagementShell.vue'
import { ApiError } from '../api/client'
import {
  learningApi,
  type Course,
  type CourseCatalogSection,
  type CourseCatalogTask,
  type KnowledgePoint,
  type LearningClass,
  type Teacher,
} from '../api/learning'
import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()
const courses = ref<Course[]>([])
const classes = ref<LearningClass[]>([])
const teachers = ref<Teacher[]>([])
const catalog = ref<CourseCatalogSection[]>([])
const selectedCourse = ref<Course | null>(null)
const editingCourseId = ref<number | null>(null)
const showCourseForm = ref(false)
const pointEditorOpen = ref(false)
const editingPointId = ref<number | null>(null)
const sectionTitle = ref('')
const taskTitles = reactive<Record<number, string>>({})
const expandedSectionIds = ref<Set<number>>(new Set())
const saving = ref(false)
const loading = ref(true)
const message = ref('')
const errorMessage = ref('')
const courseForm = reactive({ code: '', name: '', description: '', teacher_id: 0, class_ids: [] as number[], is_active: true })
const pointForm = reactive({ task_id: 0, title: '', content: '', periods: 2, is_published: false })
const allTasks = computed(() => catalog.value.flatMap((section) => section.tasks.map((task) => ({
  ...task, sectionOrder: section.order, sectionTitle: section.title,
}))))

function isSectionExpanded(sectionId: number) {
  return expandedSectionIds.value.has(sectionId)
}

function setSectionExpanded(sectionId: number, expanded: boolean) {
  const next = new Set(expandedSectionIds.value)
  if (expanded) next.add(sectionId)
  else next.delete(sectionId)
  expandedSectionIds.value = next
}

function toggleSection(sectionId: number) {
  setSectionExpanded(sectionId, !isSectionExpanded(sectionId))
}

function expandAllSections() {
  expandedSectionIds.value = new Set(catalog.value.map((section) => section.id))
}

function collapseAllSections() {
  expandedSectionIds.value = new Set()
}

function pointCount(section: CourseCatalogSection) {
  return section.tasks.reduce((total, task) => total + task.knowledge_points.length, 0)
}

function expandTaskSection(taskId: number) {
  const section = catalog.value.find((item) => item.tasks.some((task) => task.id === taskId))
  if (section) setSectionExpanded(section.id, true)
}

function errorText(error: unknown) {
  if (!(error instanceof ApiError)) return '操作失败，请稍后重试'
  const detail = Object.values(error.details)[0]
  return Array.isArray(detail) ? String(detail[0]) : error.message
}

async function load() {
  loading.value = true
  try {
    const [courseData, classData] = await Promise.all([
      learningApi.courses(true), learningApi.classes(),
    ])
    courses.value = courseData.items
    classes.value = classData.items
    if (auth.user?.role === 'admin') teachers.value = await learningApi.teachers()
    if (selectedCourse.value) {
      selectedCourse.value = courses.value.find((item) => item.id === selectedCourse.value?.id) ?? null
    }
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    loading.value = false
  }
}

function newCourse() {
  editingCourseId.value = null
  Object.assign(courseForm, { code: '', name: '', description: '', teacher_id: teachers.value[0]?.id ?? 0, class_ids: [], is_active: true })
  showCourseForm.value = true
  selectedCourse.value = null
}

function editCourse(course: Course) {
  editingCourseId.value = course.id
  Object.assign(courseForm, {
    code: course.code, name: course.name, description: course.description,
    teacher_id: course.teacher_id,
    class_ids: course.classes.map((item) => item.id), is_active: course.is_active,
  })
  showCourseForm.value = true
  selectedCourse.value = null
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

async function submitCourse() {
  saving.value = true
  errorMessage.value = ''
  try {
    const payload = {
      code: courseForm.code.trim(), name: courseForm.name.trim(), description: courseForm.description.trim(),
      class_ids: courseForm.class_ids, is_active: courseForm.is_active,
      ...(auth.user?.role === 'admin' ? { teacher_id: courseForm.teacher_id } : {}),
    }
    if (editingCourseId.value) await learningApi.updateCourse(editingCourseId.value, payload)
    else await learningApi.createCourse(payload)
    message.value = editingCourseId.value ? '课程已更新' : '课程已创建'
    showCourseForm.value = false
    await load()
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

async function toggleCourse(course: Course) {
  try {
    if (course.is_active) await learningApi.disableCourse(course.id)
    else await learningApi.updateCourse(course.id, { is_active: true })
    message.value = course.is_active ? '课程已停用' : '课程已启用'
    await load()
  } catch (error) {
    errorMessage.value = errorText(error)
  }
}

async function manageCatalog(course: Course) {
  selectedCourse.value = course
  showCourseForm.value = false
  pointEditorOpen.value = false
  errorMessage.value = ''
  try {
    catalog.value = await learningApi.courseCatalog(course.id)
    expandedSectionIds.value = new Set(catalog.value[0] ? [catalog.value[0].id] : [])
  } catch (error) {
    errorMessage.value = errorText(error)
  }
}

async function refreshCatalog() {
  if (!selectedCourse.value) return
  catalog.value = await learningApi.courseCatalog(selectedCourse.value.id)
}

async function addSection() {
  if (!selectedCourse.value || !sectionTitle.value.trim()) return
  saving.value = true
  try {
    const section = await learningApi.createCatalogSection(selectedCourse.value.id, sectionTitle.value.trim())
    sectionTitle.value = ''
    message.value = '一级目录已添加，编号已自动更新'
    await refreshCatalog()
    setSectionExpanded(section.id, true)
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

async function renameSection(section: CourseCatalogSection) {
  if (!selectedCourse.value) return
  const title = window.prompt('修改一级目录名称', section.title)?.trim()
  if (!title || title === section.title) return
  try {
    await learningApi.updateCatalogSection(selectedCourse.value.id, section.id, title)
    message.value = '一级目录已更新'
    await refreshCatalog()
  } catch (error) {
    errorMessage.value = errorText(error)
  }
}

async function removeSection(section: CourseCatalogSection) {
  if (!selectedCourse.value || !window.confirm(`删除“${section.title}”会同时删除其任务和知识点，确定继续吗？`)) return
  try {
    await learningApi.deleteCatalogSection(selectedCourse.value.id, section.id)
    message.value = '一级目录已删除，后续编号已自动更新'
    await Promise.all([refreshCatalog(), load()])
  } catch (error) {
    errorMessage.value = errorText(error)
  }
}

async function addTask(section: CourseCatalogSection) {
  if (!selectedCourse.value) return
  const title = taskTitles[section.id]?.trim()
  if (!title) return
  saving.value = true
  try {
    await learningApi.createCatalogTask(selectedCourse.value.id, section.id, title)
    taskTitles[section.id] = ''
    message.value = '二级目录已添加，编号已自动更新'
    await refreshCatalog()
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

async function renameTask(task: CourseCatalogTask) {
  if (!selectedCourse.value) return
  const title = window.prompt('修改二级目录名称', task.title)?.trim()
  if (!title || title === task.title) return
  try {
    await learningApi.updateCatalogTask(selectedCourse.value.id, task.id, title)
    message.value = '二级目录已更新'
    await refreshCatalog()
  } catch (error) {
    errorMessage.value = errorText(error)
  }
}

async function removeTask(task: CourseCatalogTask) {
  if (!selectedCourse.value || !window.confirm(`删除“${task.title}”会同时删除其中知识点，确定继续吗？`)) return
  try {
    await learningApi.deleteCatalogTask(selectedCourse.value.id, task.id)
    message.value = '二级目录已删除，后续编号已自动更新'
    await Promise.all([refreshCatalog(), load()])
  } catch (error) {
    errorMessage.value = errorText(error)
  }
}

function shiftedIds(items: Array<{ id: number }>, index: number, delta: number) {
  const target = index + delta
  if (target < 0 || target >= items.length) return null
  const ids = items.map((item) => item.id)
  ;[ids[index], ids[target]] = [ids[target], ids[index]]
  return ids
}

async function moveItems(level: 'section' | 'task' | 'point', parentId: number | null, items: Array<{ id: number }>, index: number, delta: number) {
  if (!selectedCourse.value) return
  const ids = shiftedIds(items, index, delta)
  if (!ids) return
  saving.value = true
  try {
    catalog.value = await learningApi.reorderCatalog(selectedCourse.value.id, level, parentId, ids)
    message.value = '排序及三级编号已更新'
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

function openNewPoint(task: CourseCatalogTask) {
  editingPointId.value = null
  Object.assign(pointForm, { task_id: task.id, title: '', content: '', periods: 2, is_published: false })
  pointEditorOpen.value = true
  expandTaskSection(task.id)
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

function editPoint(point: KnowledgePoint) {
  editingPointId.value = point.id
  Object.assign(pointForm, {
    task_id: point.task_id, title: point.title, content: point.content,
    periods: point.periods, is_published: point.is_published,
  })
  pointEditorOpen.value = true
  expandTaskSection(point.task_id)
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

async function submitPoint() {
  if (!selectedCourse.value) return
  saving.value = true
  errorMessage.value = ''
  const payload = {
    task_id: pointForm.task_id, title: pointForm.title.trim(), content: pointForm.content.trim(),
    periods: pointForm.periods, is_published: pointForm.is_published,
  }
  try {
    if (editingPointId.value) {
      await learningApi.updateKnowledgePoint(selectedCourse.value.id, editingPointId.value, payload)
    } else {
      await learningApi.createKnowledgePoint(selectedCourse.value.id, payload)
    }
    message.value = editingPointId.value ? '知识点已更新，编号已自动同步' : '知识点已创建，编号已自动生成'
    pointEditorOpen.value = false
    await Promise.all([refreshCatalog(), load()])
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    saving.value = false
  }
}

async function deletePoint(point: KnowledgePoint) {
  if (!selectedCourse.value || !window.confirm(`确定删除知识点“${point.title}”吗？`)) return
  try {
    await learningApi.deleteKnowledgePoint(selectedCourse.value.id, point.id)
    message.value = '知识点已删除，后续编号已自动更新'
    await Promise.all([refreshCatalog(), load()])
  } catch (error) {
    errorMessage.value = errorText(error)
  }
}

onMounted(load)
</script>

<template>
  <ManagementShell title="课程与三级目录" description="按一级章节、二级任务、三级知识点组织课程，目录编号由系统自动维护。">
    <template #actions><button class="button primary" @click="newCourse">新建课程</button></template>
    <p v-if="message" class="success" role="status">{{ message }}</p>
    <p v-if="errorMessage" class="notice" role="alert">{{ errorMessage }}</p>

    <form v-if="showCourseForm" class="card panel form-grid" @submit.prevent="submitCourse">
      <div class="form-field"><label>课程编号</label><input v-model="courseForm.code" maxlength="32" required /></div>
      <div class="form-field"><label>课程名称</label><input v-model="courseForm.name" maxlength="120" required /></div>
      <div v-if="auth.user?.role === 'admin'" class="form-field"><label>授课教师</label><select v-model.number="courseForm.teacher_id" required><option :value="0" disabled>请选择</option><option v-for="teacher in teachers" :key="teacher.id" :value="teacher.id">{{ teacher.display_name }}（{{ teacher.teacher_number }}）</option></select></div>
      <div class="form-field"><label>状态</label><select v-model="courseForm.is_active"><option :value="true">启用</option><option :value="false">停用</option></select></div>
      <div class="form-field full"><label>课程简介</label><textarea v-model="courseForm.description" /></div>
      <fieldset class="class-picker form-field full"><legend>授课班级</legend><label v-for="item in classes" :key="item.id"><input v-model="courseForm.class_ids" type="checkbox" :value="item.id" />{{ item.name }}（{{ item.code }}）</label><span v-if="!classes.length" class="muted">请先创建班级</span></fieldset>
      <div class="actions form-field full"><button class="button primary" :disabled="saving">{{ saving ? '保存中…' : '保存课程' }}</button><button class="button ghost" type="button" @click="showCourseForm = false">取消</button></div>
    </form>

    <section v-if="selectedCourse" class="catalog-layout">
      <header class="catalog-heading">
        <div><p class="eyebrow">THREE-LEVEL CATALOG</p><h2>{{ selectedCourse.name }} · 三级目录</h2><p class="muted">第三级代表一堂课的具体知识点，可设置课时；上下移动后编号自动重排。</p></div>
        <div class="actions"><button class="button ghost" @click="expandAllSections">展开全部</button><button class="button ghost" @click="collapseAllSections">折叠全部</button><button class="button ghost" @click="selectedCourse = null; pointEditorOpen = false">返回课程列表</button></div>
      </header>

      <form v-if="pointEditorOpen" class="card panel form-grid point-editor" @submit.prevent="submitPoint">
        <div class="form-field full"><h3>{{ editingPointId ? '编辑三级知识点' : '新增三级知识点' }}</h3></div>
        <div class="form-field"><label>所属二级目录</label><select v-model.number="pointForm.task_id" required><option v-for="task in allTasks" :key="task.id" :value="task.id">{{ task.sectionOrder }}.{{ task.order }} {{ task.sectionTitle }} / {{ task.title }}</option></select></div>
        <div class="form-field"><label>课时数</label><input v-model.number="pointForm.periods" type="number" min="1" max="20" required /></div>
        <div class="form-field full"><label>知识点名称</label><input v-model="pointForm.title" maxlength="160" required /></div>
        <div class="form-field"><label>发布状态</label><select v-model="pointForm.is_published"><option :value="false">草稿</option><option :value="true">发布</option></select></div>
        <div class="form-field full"><label>知识点正文</label><textarea v-model="pointForm.content" rows="7" /></div>
        <div class="actions form-field full"><button class="button primary" :disabled="saving">{{ saving ? '保存中…' : '保存知识点' }}</button><button class="button ghost" type="button" @click="pointEditorOpen = false">取消</button></div>
      </form>

      <form class="card panel add-section" @submit.prevent="addSection">
        <label>新增一级目录</label><input v-model="sectionTitle" maxlength="160" placeholder="例如：项目二 数据处理" required /><button class="button primary" :disabled="saving">添加章节</button>
      </form>

      <article v-for="(section, sectionIndex) in catalog" :key="section.id" class="card section-card">
        <header class="section-heading">
          <button class="section-toggle" type="button" :aria-expanded="isSectionExpanded(section.id)" :aria-controls="`section-content-${section.id}`" @click="toggleSection(section.id)"><span class="collapse-icon" aria-hidden="true">{{ isSectionExpanded(section.id) ? '▼' : '▶' }}</span><span class="catalog-code">{{ section.order }}</span><span class="section-title"><small>一级目录 · {{ section.tasks.length }} 个二级目录 / {{ pointCount(section) }} 个知识点</small><strong>{{ section.title }}</strong></span></button>
          <div class="actions"><button class="button ghost compact" :disabled="sectionIndex === 0 || saving" @click="moveItems('section', null, catalog, sectionIndex, -1)">上移</button><button class="button ghost compact" :disabled="sectionIndex === catalog.length - 1 || saving" @click="moveItems('section', null, catalog, sectionIndex, 1)">下移</button><button class="button ghost compact" @click="renameSection(section)">编辑</button><button class="button danger compact" @click="removeSection(section)">删除</button></div>
        </header>
        <div :id="`section-content-${section.id}`" v-show="isSectionExpanded(section.id)">
          <form class="inline-add" @submit.prevent="addTask(section)"><input v-model="taskTitles[section.id]" maxlength="160" placeholder="新增二级任务，例如：文本格式设置" required /><button class="button ghost compact" :disabled="saving">添加任务</button></form>

          <section v-for="(task, taskIndex) in section.tasks" :key="task.id" class="task-card">
            <header class="task-heading">
              <div><span class="task-code">{{ section.order }}.{{ task.order }}</span><strong>{{ task.title }}</strong></div>
              <div class="actions"><button class="button ghost compact" :disabled="taskIndex === 0 || saving" @click="moveItems('task', section.id, section.tasks, taskIndex, -1)">上移</button><button class="button ghost compact" :disabled="taskIndex === section.tasks.length - 1 || saving" @click="moveItems('task', section.id, section.tasks, taskIndex, 1)">下移</button><button class="button ghost compact" @click="renameTask(task)">编辑</button><button class="button primary compact" @click="openNewPoint(task)">添加知识点</button><button class="button danger compact" @click="removeTask(task)">删除</button></div>
            </header>
            <div class="point-list">
              <article v-for="(point, pointIndex) in task.knowledge_points" :key="point.id" class="point-row">
                <span class="point-code">{{ point.code }}</span><div><strong>{{ point.title }}</strong><small>{{ point.periods }} 课时 · {{ point.is_published ? '已发布' : '草稿' }}</small></div>
                <div class="actions"><button class="button ghost compact" :disabled="pointIndex === 0 || saving" @click="moveItems('point', task.id, task.knowledge_points, pointIndex, -1)">上移</button><button class="button ghost compact" :disabled="pointIndex === task.knowledge_points.length - 1 || saving" @click="moveItems('point', task.id, task.knowledge_points, pointIndex, 1)">下移</button><button class="button ghost compact" @click="editPoint(point)">编辑</button><button class="button danger compact" @click="deletePoint(point)">删除</button></div>
              </article>
              <p v-if="!task.knowledge_points.length" class="muted empty-row">暂无三级知识点。</p>
            </div>
          </section>
          <p v-if="!section.tasks.length" class="muted empty-row">暂无二级任务，请先添加任务。</p>
        </div>
      </article>
      <section v-if="!catalog.length" class="card panel empty-catalog"><h3>还没有课程目录</h3><p class="muted">先在上方创建一级目录，再逐级添加任务和知识点。</p></section>
    </section>

    <section v-else class="card panel table-wrap">
      <p v-if="loading" class="muted">正在加载课程…</p>
      <table v-else class="data-table"><thead><tr><th>编号</th><th>课程</th><th>教师</th><th>班级</th><th>知识点</th><th>状态</th><th>操作</th></tr></thead><tbody>
        <tr v-for="course in courses" :key="course.id"><td>{{ course.code }}</td><td><strong>{{ course.name }}</strong><br /><small>{{ course.description || '暂无简介' }}</small></td><td>{{ course.teacher_name }}</td><td>{{ course.classes.map((item) => item.name).join('、') || '未绑定' }}</td><td>{{ course.knowledge_point_count }}</td><td><span class="status" :class="{ off: !course.is_active }">{{ course.is_active ? '启用' : '停用' }}</span></td><td><div class="actions"><button class="button ghost" @click="manageCatalog(course)">三级目录</button><button class="button ghost" @click="editCourse(course)">编辑</button><button class="button" :class="course.is_active ? 'danger' : 'ghost'" @click="toggleCourse(course)">{{ course.is_active ? '停用' : '启用' }}</button></div></td></tr>
        <tr v-if="!courses.length"><td colspan="7" class="muted">暂无课程，请先创建。</td></tr>
      </tbody></table>
    </section>
  </ManagementShell>
</template>

<style scoped>
.card { margin-bottom: 24px; }
.class-picker { border: 1px solid #dce7ed; border-radius: 10px; padding: 14px; display: flex; flex-wrap: wrap; gap: 12px 20px; }
.class-picker label { display: flex; align-items: center; gap: 7px; font-weight: 500; }
.class-picker input { width: auto; }
.data-table .button, .compact { min-height: 32px; padding: 6px 9px; font-size: 12px; }
small { color: #718697; }
.catalog-layout { display: grid; gap: 16px; }
.catalog-heading, .section-heading, .task-heading { display: flex; align-items: center; justify-content: space-between; gap: 18px; }
.catalog-heading { align-items: flex-end; margin-bottom: 6px; }
.catalog-heading h2, .section-heading h3, .point-editor h3 { margin: 0; }
.catalog-heading p { margin: 5px 0 0; }
.add-section, .inline-add { display: flex; align-items: center; gap: 10px; }
.add-section { padding: 16px 18px; }
.add-section label { font-weight: 800; white-space: nowrap; }
.add-section input, .inline-add input { flex: 1; min-width: 0; border: 1px solid #bfd0db; border-radius: 9px; padding: 10px 12px; font: inherit; }
.section-card { overflow: hidden; padding: 0; border: 1px solid #dfe8f0; }
.section-heading { padding: 18px 20px; background: #f5f8ff; }
.section-toggle, .task-heading > div:first-child { display: flex; align-items: center; gap: 12px; }
.section-toggle { min-width: 0; padding: 0; border: 0; color: inherit; background: transparent; text-align: left; cursor: pointer; font: inherit; }
.section-toggle:focus-visible { outline: 3px solid rgba(67, 91, 220, .28); outline-offset: 4px; border-radius: 8px; }
.collapse-icon { width: 16px; color: #435bdc; font-size: 13px; }
.section-title { display: grid; gap: 3px; }
.section-title strong { font-size: 18px; }
.catalog-code, .task-code, .point-code { display: grid; place-items: center; flex: 0 0 auto; border-radius: 10px; background: #435bdc; color: #fff; font-weight: 900; }
.catalog-code { width: 42px; height: 42px; font-size: 18px; }
.task-code { min-width: 48px; height: 32px; padding: 0 8px; background: #e7edff; color: #344ab7; }
.point-code { min-width: 62px; height: 32px; padding: 0 8px; background: #eef8f5; color: #13745b; }
.inline-add { padding: 12px 20px; border-top: 1px solid #e6edf5; border-bottom: 1px solid #e6edf5; background: #fbfdff; }
.task-card { margin: 16px 20px; border: 1px solid #e1e8ef; border-radius: 12px; overflow: hidden; }
.task-heading { padding: 13px 15px; background: #fafbfe; }
.point-list { padding: 0 15px; }
.point-row { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; align-items: center; gap: 12px; padding: 12px 0; border-top: 1px solid #edf1f5; }
.point-row > div:nth-child(2) { display: grid; gap: 4px; }
.empty-row { padding: 13px 4px; margin: 0; }
.empty-catalog { text-align: center; padding: 34px; }
.empty-catalog h3 { margin: 0 0 6px; }
@media (max-width: 900px) { .catalog-heading, .section-heading, .task-heading { align-items: stretch; flex-direction: column; } .point-row { grid-template-columns: auto 1fr; } .point-row .actions { grid-column: 1 / -1; } }
@media (max-width: 680px) { .add-section, .inline-add { align-items: stretch; flex-direction: column; } .add-section input, .inline-add input { width: 100%; box-sizing: border-box; } }
</style>
