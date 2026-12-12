<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ApiError } from '../api/client'
import { learningApi, type CourseCatalogSection } from '../api/learning'

const props = withDefaults(defineProps<{
  courseId: number
  modelValue: number
  required?: boolean
}>(), { required: false })

const emit = defineEmits<{ 'update:modelValue': [value: number] }>()

const catalog = ref<CourseCatalogSection[]>([])
const sectionId = ref(0)
const taskId = ref(0)
const loading = ref(false)
const errorMessage = ref('')
let loadSequence = 0

const selectedSection = computed(() => (
  catalog.value.find((section) => section.id === sectionId.value) ?? null
))
const selectedTask = computed(() => (
  selectedSection.value?.tasks.find((task) => task.id === taskId.value) ?? null
))
const availablePoints = computed(() => selectedTask.value?.knowledge_points ?? [])
const pointCount = computed(() => catalog.value.reduce(
  (total, section) => total + section.tasks.reduce(
    (taskTotal, task) => taskTotal + task.knowledge_points.length,
    0,
  ),
  0,
))

function syncSelection(pointId: number) {
  if (!pointId) {
    sectionId.value = 0
    taskId.value = 0
    return
  }
  for (const section of catalog.value) {
    for (const task of section.tasks) {
      if (task.knowledge_points.some((point) => point.id === pointId)) {
        sectionId.value = section.id
        taskId.value = task.id
        return
      }
    }
  }
  sectionId.value = 0
  taskId.value = 0
}

function errorText(error: unknown) {
  return error instanceof ApiError ? error.message : '课程目录加载失败，请稍后重试'
}

async function loadCatalog(courseId: number) {
  const sequence = ++loadSequence
  catalog.value = []
  sectionId.value = 0
  taskId.value = 0
  errorMessage.value = ''
  if (!courseId) return
  loading.value = true
  try {
    const data = await learningApi.courseCatalog(courseId)
    if (sequence !== loadSequence) return
    catalog.value = data
    syncSelection(props.modelValue)
  } catch (error) {
    if (sequence === loadSequence) errorMessage.value = errorText(error)
  } finally {
    if (sequence === loadSequence) loading.value = false
  }
}

function sectionChanged() {
  taskId.value = 0
  emit('update:modelValue', 0)
}

function taskChanged() {
  emit('update:modelValue', 0)
}

function pointChanged(event: Event) {
  emit('update:modelValue', Number((event.target as HTMLSelectElement).value))
}

watch(() => props.courseId, loadCatalog, { immediate: true })
watch(() => props.modelValue, (value) => {
  if (value) syncSelection(value)
})
</script>

<template>
  <div class="catalog-selector form-field full">
    <div class="catalog-selector__heading">
      <div><strong>匹配课程三级目录</strong><small>依次选择一级目录、二级目录和三级知识点</small></div>
      <span v-if="loading" class="muted">目录加载中…</span>
    </div>
    <p v-if="errorMessage" class="notice" role="alert">{{ errorMessage }}</p>
    <p v-else-if="courseId && !loading && !pointCount" class="catalog-selector__empty">
      当前课程还没有三级知识点，请先到“课程与三级目录”中完成配置。
    </p>
    <div class="catalog-selector__fields">
      <label>
        <span>一级目录</span>
        <select v-model.number="sectionId" :disabled="!courseId || loading || !catalog.length" :required="required" @change="sectionChanged">
          <option :value="0" disabled>请选择一级目录</option>
          <option v-for="section in catalog" :key="section.id" :value="section.id">
            {{ section.order }} {{ section.title }}
          </option>
        </select>
      </label>
      <label>
        <span>二级目录</span>
        <select v-model.number="taskId" :disabled="!selectedSection" :required="required" @change="taskChanged">
          <option :value="0" disabled>请选择二级目录</option>
          <option v-for="task in selectedSection?.tasks ?? []" :key="task.id" :value="task.id">
            {{ selectedSection?.order }}.{{ task.order }} {{ task.title }}
          </option>
        </select>
      </label>
      <label>
        <span>三级知识点</span>
        <select
          :value="modelValue"
          :disabled="!selectedTask || !availablePoints.length"
          :required="required"
          @change="pointChanged"
        >
          <option :value="0" disabled>请选择三级知识点</option>
          <option v-for="point in availablePoints" :key="point.id" :value="point.id">
            {{ point.code }} {{ point.title }}{{ point.is_published ? '' : '（未发布）' }}
          </option>
        </select>
      </label>
    </div>
    <small v-if="!required" class="muted">草稿可以暂不匹配，发布前必须选择三级知识点。</small>
  </div>
</template>

<style scoped>
.catalog-selector{padding:16px;border:1px solid #dfe6f0;border-radius:12px;background:#f8faff}.catalog-selector__heading{display:flex;align-items:center;justify-content:space-between;gap:16px;margin-bottom:13px}.catalog-selector__heading>div{display:grid;gap:3px}.catalog-selector__heading small{color:#748399}.catalog-selector__fields{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}.catalog-selector__fields label{display:grid;gap:7px;font-weight:700}.catalog-selector__fields select{width:100%}.catalog-selector__empty{margin:0 0 13px;padding:10px 12px;border-radius:9px;background:#fff5df;color:#855b16}.catalog-selector>.muted{display:block;margin-top:9px}@media(max-width:760px){.catalog-selector__heading{align-items:flex-start;flex-direction:column}.catalog-selector__fields{grid-template-columns:1fr}}
</style>
