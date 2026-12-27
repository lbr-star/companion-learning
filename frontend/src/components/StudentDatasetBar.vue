<script setup lang="ts">
import { computed, ref } from 'vue'
import type { ProgrammingDatasetItem, ProgrammingDatasetSummary } from '../api/practice'
import cnStopwordsText from '../python/cn_stopwords.txt?raw'

const props = defineProps<{
  datasets: ProgrammingDatasetSummary[]
  loadDetails: () => Promise<ProgrammingDatasetItem[]>
}>()

const details = ref<ProgrammingDatasetItem[] | null>(null)
const loading = ref(false)
const activeKey = ref<string | null>(null)
const copiedPath = ref('')
const showEnv = ref(false)

const hasCustomStopwords = computed(() => props.datasets.some((item) => item.filename === 'cn_stopwords.txt'))
const stopwordsPreview = computed(() => {
  const lines = cnStopwordsText.replace(/\r\n/g, '\n').split('\n').filter(Boolean)
  return {
    total: lines.length,
    preview: lines.slice(0, 20).join('\n'),
  }
})

const activeTeacherItem = computed(() => {
  if (!activeKey.value || activeKey.value === 'builtin:cn_stopwords.txt') return null
  return details.value?.find((item) => String(item.id) === activeKey.value) ?? null
})

function formatSize(bytes: number) {
  return bytes < 1024 ? `${bytes} B` : `${(bytes / 1024).toFixed(1)} KB`
}

async function toggleTeacherPreview(id: number) {
  const key = String(id)
  if (activeKey.value === key) {
    activeKey.value = null
    return
  }
  activeKey.value = key
  if (!details.value && !loading.value) {
    loading.value = true
    try {
      details.value = await props.loadDetails()
    } finally {
      loading.value = false
    }
  }
}

function toggleBuiltinStopwords() {
  activeKey.value = activeKey.value === 'builtin:cn_stopwords.txt' ? null : 'builtin:cn_stopwords.txt'
}

async function copyPath(path: string) {
  try {
    await navigator.clipboard.writeText(path)
  } catch {
    // Ignore clipboard failure in insecure contexts.
  }
  copiedPath.value = path
  window.setTimeout(() => {
    if (copiedPath.value === path) copiedPath.value = ''
  }, 1800)
}
</script>

<template>
  <div class="student-datasets">
    <div class="sd-head">
      <strong>可用数据文件（只读 <code>/data/</code>）与运行环境</strong>
      <button type="button" class="sd-env-btn" @click="showEnv = !showEnv">
        {{ showEnv ? '收起环境说明' : '查看运行环境与支持库' }}
      </button>
    </div>

    <div class="sd-chips">
      <span v-for="ds in datasets" :key="ds.id" class="sd-chip">
        <code>{{ ds.path }}</code>
        <small>{{ formatSize(ds.size_bytes) }}</small>
        <button type="button" class="sd-btn" @click="copyPath(ds.path)">
          {{ copiedPath === ds.path ? '已复制' : '复制' }}
        </button>
        <button type="button" class="sd-btn" @click="toggleTeacherPreview(ds.id)">
          {{ activeKey === String(ds.id) ? '收起' : '预览' }}
        </button>
      </span>
      <span v-if="!hasCustomStopwords" class="sd-chip sd-builtin">
        <code>/data/cn_stopwords.txt</code>
        <small>内置中文停用词 · {{ stopwordsPreview.total }} 词</small>
        <button type="button" class="sd-btn" @click="copyPath('/data/cn_stopwords.txt')">
          {{ copiedPath === '/data/cn_stopwords.txt' ? '已复制' : '复制' }}
        </button>
        <button type="button" class="sd-btn" @click="toggleBuiltinStopwords">
          {{ activeKey === 'builtin:cn_stopwords.txt' ? '收起' : '预览' }}
        </button>
      </span>
    </div>

    <div v-if="showEnv" class="sd-env">
      <div>
        <strong>浏览器试运行（Pyodide 0.27，本地秒开）：</strong>
        <span>Python 3.12 标准库、<code>numpy</code>、<code>pandas</code>（支持直接读取 <code>/data/</code> 只读文件）</span>
      </div>
      <div>
        <strong>服务器试运行 / 正式判分（Docker 隔离沙箱）：</strong>
        <span>Python 3.12、<code>jieba 0.42</code>、<code>numpy 2.5</code>、<code>pandas 2.3</code>、<code>scikit-learn 1.10</code>、<code>nltk 3.9</code>（内置 <code>punkt_tab / stopwords / wordnet / averaged_perceptron_tagger_eng</code>）、<code>torch 2.8 (CPU)</code></span>
      </div>
      <small class="muted">提示：如需使用 <code>jieba</code> / <code>sklearn</code> / <code>nltk</code> / <code>torch</code>，请在下方「试运行环境」切换到「服务器」，正式提交默认在服务器判分。</small>
    </div>

    <div v-if="activeKey !== null" class="sd-preview">
      <template v-if="activeKey === 'builtin:cn_stopwords.txt'">
        <div class="sd-preview-head">
          <strong>/data/cn_stopwords.txt</strong>
          <small>（内置常用中文停用词表，共 {{ stopwordsPreview.total }} 项，仅展示前 20 行）</small>
        </div>
        <pre>{{ stopwordsPreview.preview }}</pre>
      </template>
      <p v-else-if="loading" class="muted">正在加载预览…</p>
      <template v-else-if="activeTeacherItem">
        <div class="sd-preview-head">
          <strong>{{ activeTeacherItem.path }}</strong>
          <small v-if="activeTeacherItem.preview_truncated">（仅显示前 20 行）</small>
        </div>
        <pre>{{ activeTeacherItem.preview }}</pre>
      </template>
    </div>
  </div>
</template>

<style scoped>
.student-datasets { margin: 6px 0 8px; padding: 10px 12px; border: 1px solid #dbe5f4; border-radius: 10px; background: #f6f9ff; font-size: 13px; }
.sd-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; margin-bottom: 6px; color: #2b4066; }
.sd-env-btn { padding: 3px 9px; border: 1px solid #cddaf0; border-radius: 999px; background: #fff; color: #36508a; font-size: 12px; font-weight: 600; cursor: pointer; }
.sd-env-btn:hover { background: #edf2ff; }
.sd-chips { display: flex; flex-wrap: wrap; gap: 8px; }
.sd-chip { display: inline-flex; align-items: center; gap: 6px; padding: 4px 10px; border: 1px solid #d1def2; border-radius: 999px; background: #fff; }
.sd-chip.sd-builtin { border-style: dashed; background: #fbfdff; }
.sd-chip code { font-weight: 700; color: #27407a; }
.sd-chip small { color: #64748b; font-size: 11px; }
.sd-btn { padding: 1px 6px; border: 1px solid #d6dfee; border-radius: 6px; background: #f8fafd; color: #36508a; font-size: 11px; cursor: pointer; }
.sd-btn:hover { background: #edf2ff; }
.sd-env { margin-top: 8px; padding: 9px 11px; border: 1px solid #d7e2f1; border-radius: 8px; background: #fff; display: grid; gap: 5px; font-size: 12px; line-height: 1.55; }
.sd-env code { padding: 0 4px; border-radius: 4px; background: #eef3fb; color: #27407a; }
.sd-preview { margin-top: 8px; padding: 8px 10px; border: 1px solid #d7e2f1; border-radius: 8px; background: #fff; }
.sd-preview-head { display: flex; gap: 8px; align-items: baseline; margin-bottom: 4px; font-size: 12px; }
.sd-preview pre { margin: 0; max-height: 200px; overflow: auto; font-size: 12px; line-height: 1.45; white-space: pre-wrap; word-break: break-all; }
</style>
