<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ApiError } from '../api/client'
import { challengeApi } from '../api/challenge'
import { practiceApi, type ProgrammingDatasetItem } from '../api/practice'

const props = defineProps<{
  ownerType: 'practice' | 'challenge'
  questionId: number | null
  practiceId?: number
  campaignId?: number
  levelId?: number
  disabled?: boolean
}>()

const emit = defineEmits<{ (e: 'changed'): void }>()

const items = ref<ProgrammingDatasetItem[]>([])
const totalBytes = ref(0)
const maxTotalBytes = ref(512 * 1024)
const maxFiles = ref(10)
const loading = ref(false)
const uploading = ref(false)
const errorMessage = ref('')
const feedback = ref('')
const previewId = ref<number | null>(null)
const fileInput = ref<HTMLInputElement | null>(null)

const previewItem = computed(() => items.value.find((item) => item.id === previewId.value) ?? null)

function formatSize(bytes: number) {
  if (bytes < 1024) return `${bytes} B`
  return `${(bytes / 1024).toFixed(1)} KB`
}

function errorText(error: unknown) {
  if (!(error instanceof ApiError)) return '操作失败，请稍后重试'
  const detail = Object.values(error.details)[0]
  return Array.isArray(detail) ? String(detail[0]) : error.message
}

async function loadDatasets() {
  errorMessage.value = ''
  feedback.value = ''
  if (!props.questionId) {
    items.value = []
    totalBytes.value = 0
    previewId.value = null
    return
  }
  loading.value = true
  try {
    const res = props.ownerType === 'practice'
      ? await practiceApi.datasets(props.practiceId!, props.questionId)
      : await challengeApi.datasets(props.campaignId!, props.levelId!, props.questionId)
    items.value = res.items
    totalBytes.value = res.total_bytes
    maxTotalBytes.value = res.max_total_bytes
    maxFiles.value = res.max_files
    if (previewId.value && !items.value.some((item) => item.id === previewId.value)) {
      previewId.value = null
    }
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    loading.value = false
  }
}

watch(
  () => [props.ownerType, props.questionId, props.practiceId, props.campaignId, props.levelId],
  () => { loadDatasets() },
  { immediate: true },
)

async function onFileSelect(event: Event) {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  input.value = ''
  if (!files.length || !props.questionId || props.disabled || uploading.value) return
  uploading.value = true
  errorMessage.value = ''
  feedback.value = ''
  let uploadedCount = 0
  try {
    for (const file of files) {
      if (!/\.(txt|csv)$/i.test(file.name)) {
        errorMessage.value = `「${file.name}」格式不支持，仅允许 .txt 或 .csv 文件`
        continue
      }
      if (file.size > maxTotalBytes.value) {
        errorMessage.value = `「${file.name}」超过 512 KB 限制`
        continue
      }
      if (props.ownerType === 'practice') {
        await practiceApi.uploadDataset(props.practiceId!, props.questionId, file)
      } else {
        await challengeApi.uploadDataset(props.campaignId!, props.levelId!, props.questionId, file)
      }
      uploadedCount++
    }
    if (uploadedCount) {
      await loadDatasets()
      feedback.value = `已上传 ${uploadedCount} 个数据集文件（已自动统一为 UTF-8 只读挂载至 /data/）`
      emit('changed')
    }
  } catch (error) {
    errorMessage.value = errorText(error)
    await loadDatasets()
  } finally {
    uploading.value = false
  }
}

async function removeDataset(item: ProgrammingDatasetItem) {
  if (!props.questionId || props.disabled) return
  if (!window.confirm(`确定删除数据集「${item.filename}」吗？`)) return
  errorMessage.value = ''
  feedback.value = ''
  try {
    if (props.ownerType === 'practice') {
      await practiceApi.deleteDataset(props.practiceId!, props.questionId, item.id)
    } else {
      await challengeApi.deleteDataset(props.campaignId!, props.levelId!, props.questionId, item.id)
    }
    await loadDatasets()
    feedback.value = `已删除「${item.filename}」`
    emit('changed')
  } catch (error) {
    errorMessage.value = errorText(error)
  }
}

async function copyPath(path: string) {
  try {
    await navigator.clipboard.writeText(path)
    feedback.value = `已复制路径：${path}`
  } catch {
    feedback.value = `读取路径：${path}`
  }
}
</script>

<template>
  <section class="dataset-manager form-field full" aria-label="教学数据集">
    <div class="dataset-head">
      <div>
        <label>教学数据集（可选，支持 TXT / CSV，单题总计 ≤ 512 KB）</label>
        <small class="muted">
          学生代码在浏览器试运行与服务器判分中均以只读方式访问 <code>/data/文件名</code>；上传时自动将 GBK/BOM 转为 UTF-8。
        </small>
      </div>
      <div v-if="questionId" class="dataset-quota">
        <span>已用 {{ formatSize(totalBytes) }} / {{ formatSize(maxTotalBytes) }}（{{ items.length }}/{{ maxFiles }}）</span>
        <input
          ref="fileInput"
          type="file"
          accept=".txt,.csv"
          multiple
          hidden
          :disabled="disabled || uploading"
          @change="onFileSelect"
        />
        <button
          type="button"
          class="button ghost compact"
          :disabled="disabled || uploading || items.length >= maxFiles"
          @click="fileInput?.click()"
        >
          {{ uploading ? '上传中…' : '上传 TXT / CSV' }}
        </button>
      </div>
    </div>

    <p v-if="!questionId" class="dataset-hint">
      请先点击下方「添加题目」保存本题；保存后点击题目旁的「编辑题目」即可上传、预览和管理教学数据集。
    </p>
    <template v-else>
      <p v-if="errorMessage" class="dataset-err" role="alert">{{ errorMessage }}</p>
      <p v-if="feedback" class="dataset-ok" role="status">{{ feedback }}</p>
      <p v-if="loading" class="muted">正在加载数据集…</p>
      <p v-else-if="!items.length" class="dataset-empty">
        暂未上传数据集。上传后学生可直接使用 <code>pd.read_csv('/data/news.csv')</code> 或 <code>open('/data/stopwords.txt', encoding='utf-8')</code>。
      </p>
      <ul v-else class="dataset-list">
        <li v-for="item in items" :key="item.id" class="dataset-row">
          <div class="dataset-info">
            <code>{{ item.path }}</code>
            <small>{{ formatSize(item.size_bytes) }}</small>
          </div>
          <div class="actions">
            <button type="button" class="button ghost compact" @click="copyPath(item.path)">复制路径</button>
            <button
              type="button"
              class="button ghost compact"
              @click="previewId = previewId === item.id ? null : item.id"
            >
              {{ previewId === item.id ? '收起预览' : '预览前 20 行' }}
            </button>
            <button
              type="button"
              class="button danger compact"
              :disabled="disabled"
              @click="removeDataset(item)"
            >
              删除
            </button>
          </div>
        </li>
      </ul>
      <div v-if="previewItem" class="dataset-preview">
        <div class="preview-title">
          <strong>{{ previewItem.path }}</strong>
          <small v-if="previewItem.preview_truncated">（仅展示前 20 行）</small>
        </div>
        <pre>{{ previewItem.preview }}</pre>
      </div>
    </template>
  </section>
</template>

<style scoped>
.dataset-manager { padding: 14px; border: 1px solid #dce5f2; border-radius: 12px; background: #f9fbff; }
.dataset-head { display: flex; align-items: start; justify-content: space-between; gap: 12px; flex-wrap: wrap; margin-bottom: 10px; }
.dataset-head label { display: block; font-weight: 700; margin-bottom: 4px; }
.dataset-quota { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; font-size: 12px; color: #4c607a; }
.dataset-hint, .dataset-empty { margin: 4px 0 0; font-size: 13px; color: #5b6d85; }
.dataset-err { margin: 6px 0; padding: 8px 10px; border-radius: 8px; background: #fff0f2; color: #a3263d; font-size: 13px; }
.dataset-ok { margin: 6px 0; padding: 8px 10px; border-radius: 8px; background: #eaf7ef; color: #196844; font-size: 13px; }
.dataset-list { list-style: none; margin: 8px 0 0; padding: 0; display: grid; gap: 8px; }
.dataset-row { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; padding: 8px 12px; border: 1px solid #e1e8f2; border-radius: 10px; background: #fff; }
.dataset-info { display: flex; align-items: baseline; gap: 8px; }
.dataset-info code { font-weight: 700; color: #2d4373; }
.dataset-info small { color: #64748b; font-size: 12px; }
.dataset-preview { margin-top: 10px; padding: 10px 12px; border: 1px solid #d5e0ef; border-radius: 10px; background: #fff; }
.preview-title { display: flex; align-items: baseline; gap: 8px; margin-bottom: 6px; font-size: 13px; }
.dataset-preview pre { margin: 0; max-height: 220px; overflow: auto; font-size: 12px; line-height: 1.45; white-space: pre-wrap; word-break: break-all; color: #1f2937; }
.compact { padding: 5px 10px; font-size: 12px; }
</style>
