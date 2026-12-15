<script setup lang="ts">
import { computed, nextTick, reactive, ref, watch } from 'vue'
import CourseCatalogSelector from './CourseCatalogSelector.vue'
import PythonCodeEditor from './PythonCodeEditor.vue'
import { ApiError } from '../api/client'
import {
  challengeApi,
  type ChallengeCampaign,
  type ChallengeImportCampaign,
  type ChallengeImportDraft,
  type ChallengeImportIssue,
  type ChallengeImportPreview,
  type ChallengeImportQuestion,
  type ChallengeImportSummary,
} from '../api/challenge'
import type { Course } from '../api/learning'

const props = defineProps<{ courses: Course[] }>()
const emit = defineEmits<{
  (e: 'cancel'): void
  (e: 'imported', payload: {
    campaigns: ChallengeCampaign[]
    campaign: ChallengeCampaign | null
    summary: ChallengeImportSummary
  }): void
}>()

const uploadCourseId = ref(props.courses[0]?.id ?? 0)
const uploadClassId = ref(props.courses[0]?.classes[0]?.id ?? 0)
const selectedFile = ref<File | null>(null)
const fileInput = ref<HTMLInputElement | null>(null)
const downloading = ref<'' | 'xlsx' | 'md'>('')
const parsing = ref(false)
const revalidating = ref(false)
const confirming = ref(false)
const errorMessage = ref('')
const preview = ref<ChallengeImportPreview | null>(null)
const dirty = ref(false)
const issuesOnly = ref(false)

const campExpanded = reactive<Record<number, boolean>>({})
const lvlExpanded = reactive<Record<string, boolean>>({})
const qExpanded = reactive<Record<string, boolean>>({})
const starterEnabledKeys = reactive<Record<string, boolean>>({})

watch(() => props.courses, (list) => {
  if (!uploadCourseId.value && list.length) {
    uploadCourseId.value = list[0]?.id ?? 0
    uploadClassId.value = list[0]?.classes[0]?.id ?? 0
  }
}, { immediate: true })

const uploadCourse = computed(() => props.courses.find((c) => c.id === uploadCourseId.value) ?? null)
const draftCourse = computed(() => {
  const id = preview.value?.draft.course ?? 0
  return props.courses.find((c) => c.id === id) ?? null
})

function errorText(error: unknown) {
  if (!(error instanceof ApiError)) return '操作失败，请稍后重试'
  const detail = Object.values(error.details)[0]
  return Array.isArray(detail) ? String(detail[0]) : error.message
}

function lKey(ci: number, li: number) {
  return `${ci}-${li}`
}

function qKey(ci: number, li: number, qi: number) {
  return `${ci}-${li}-${qi}`
}

function typeLabel(type: string) {
  return ({
    single_choice: '单选题',
    multiple_choice: '多选题',
    true_false: '判断题',
    fill_blank: '填空题',
    short_answer: '简答题',
    programming: 'Python 编程题',
  } as Record<string, string>)[type] || `未知题型(${type || '空'})`
}

function campaignQuestionCount(camp: ChallengeImportCampaign) {
  return camp.levels.reduce((sum, lvl) => sum + lvl.questions.length, 0)
}

function onUploadCourseChange() {
  uploadClassId.value = uploadCourse.value?.classes[0]?.id ?? 0
}

function onDraftCourseChange() {
  if (!preview.value) return
  preview.value.draft.learning_class = draftCourse.value?.classes[0]?.id ?? 0
  for (const camp of preview.value.draft.campaigns) {
    camp.knowledge_point = null
  }
  markDirty()
}

function onFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0] ?? null
  errorMessage.value = ''
  if (file && file.size > 5 * 1024 * 1024) {
    errorMessage.value = '导入文件不能超过 5 MB'
    selectedFile.value = null
    input.value = ''
    return
  }
  selectedFile.value = file
}

async function downloadTemplate(format: 'xlsx' | 'md') {
  if (downloading.value) return
  downloading.value = format
  errorMessage.value = ''
  try {
    await challengeApi.downloadImportTemplate(format)
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    downloading.value = ''
  }
}

function clearMaps() {
  Object.keys(campExpanded).forEach((k) => delete campExpanded[Number(k)])
  Object.keys(lvlExpanded).forEach((k) => delete lvlExpanded[k])
  Object.keys(qExpanded).forEach((k) => delete qExpanded[k])
  Object.keys(starterEnabledKeys).forEach((k) => delete starterEnabledKeys[k])
}

function syncExpansionFromPreview(data: ChallengeImportPreview) {
  clearMaps()
  const compactMode = data.draft.campaigns.length > 1 || data.summary.level_count > 4

  data.draft.campaigns.forEach((camp, ci) => {
    campExpanded[ci] = !compactMode
    camp.levels.forEach((lvl, li) => {
      lvlExpanded[lKey(ci, li)] = !compactMode
      lvl.questions.forEach((q, qi) => {
        const key = qKey(ci, li, qi)
        if (q.question_type === 'programming' && q.starter_code.trim()) {
          starterEnabledKeys[key] = true
        }
      })
    })
  })

  // 自动展开所有包含阻塞错误的主题 / 关卡 / 题目，便于教师直接在线修正
  for (const issue of data.errors) {
    if (issue.campaign_index !== undefined) {
      campExpanded[issue.campaign_index] = true
      if (issue.level_index !== undefined) {
        lvlExpanded[lKey(issue.campaign_index, issue.level_index)] = true
        if (issue.question_index !== undefined) {
          qExpanded[qKey(issue.campaign_index, issue.level_index, issue.question_index)] = true
        }
      }
    }
  }

  // 若是大批量文档且没有任何错误，默认展开第一个主题方便直观预览
  if (compactMode && !data.errors.length && data.draft.campaigns.length > 0) {
    campExpanded[0] = true
    if (data.draft.campaigns[0]?.levels.length) {
      lvlExpanded[lKey(0, 0)] = true
    }
  }
}

function expandAll(open: boolean) {
  if (!preview.value) return
  preview.value.draft.campaigns.forEach((camp, ci) => {
    campExpanded[ci] = open
    camp.levels.forEach((_, li) => {
      lvlExpanded[lKey(ci, li)] = open
    })
  })
}

async function parseFile() {
  if (!selectedFile.value || parsing.value) return
  parsing.value = true
  errorMessage.value = ''
  try {
    const data = await challengeApi.previewImportFile(selectedFile.value, {
      course_id: uploadCourseId.value || undefined,
      learning_class_id: uploadClassId.value || undefined,
    })
    preview.value = data
    dirty.value = false
    issuesOnly.value = false
    syncExpansionFromPreview(data)
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    parsing.value = false
  }
}

function markDirty() {
  dirty.value = true
}

function campaignDirectErrors(ci: number) {
  return preview.value?.errors.filter((e) => e.scope === 'campaign' && e.campaign_index === ci) ?? []
}

function campaignDirectWarnings(ci: number) {
  return preview.value?.warnings.filter((w) => w.scope === 'campaign' && w.campaign_index === ci) ?? []
}

function campaignAllErrorsCount(ci: number) {
  return preview.value?.errors.filter((e) => e.campaign_index === ci).length ?? 0
}

function campaignAllWarningsCount(ci: number) {
  return preview.value?.warnings.filter((w) => w.campaign_index === ci).length ?? 0
}

function levelDirectErrors(ci: number, li: number) {
  return preview.value?.errors.filter(
    (e) => e.scope === 'level' && e.campaign_index === ci && e.level_index === li,
  ) ?? []
}

function levelDirectWarnings(ci: number, li: number) {
  return preview.value?.warnings.filter(
    (w) => w.scope === 'level' && w.campaign_index === ci && w.level_index === li,
  ) ?? []
}

function levelAllErrorsCount(ci: number, li: number) {
  return preview.value?.errors.filter((e) => e.campaign_index === ci && e.level_index === li).length ?? 0
}

function levelAllWarningsCount(ci: number, li: number) {
  return preview.value?.warnings.filter((w) => w.campaign_index === ci && w.level_index === li).length ?? 0
}

function questionErrors(ci: number, li: number, qi: number) {
  return preview.value?.errors.filter(
    (e) => e.scope === 'question' && e.campaign_index === ci && e.level_index === li && e.question_index === qi,
  ) ?? []
}

function questionWarnings(ci: number, li: number, qi: number) {
  return preview.value?.warnings.filter(
    (w) => w.scope === 'question' && w.campaign_index === ci && w.level_index === li && w.question_index === qi,
  ) ?? []
}

function shouldShowCampaign(ci: number) {
  if (!issuesOnly.value) return true
  return campaignAllErrorsCount(ci) > 0 || campaignAllWarningsCount(ci) > 0
}

function shouldShowLevel(ci: number, li: number) {
  if (!issuesOnly.value) return true
  return levelAllErrorsCount(ci, li) > 0 || levelAllWarningsCount(ci, li) > 0
}

function shouldShowQuestion(ci: number, li: number, qi: number) {
  if (!issuesOnly.value) return true
  return questionErrors(ci, li, qi).length > 0 || questionWarnings(ci, li, qi).length > 0
}

async function focusIssue(issue: ChallengeImportIssue) {
  if (issue.scope === 'global' || issue.campaign_index === undefined) {
    document.getElementById('import-global-card')?.scrollIntoView({ behavior: 'smooth', block: 'center' })
    return
  }
  const ci = issue.campaign_index
  campExpanded[ci] = true
  if (issue.level_index !== undefined) {
    lvlExpanded[lKey(ci, issue.level_index)] = true
  }
  if (issue.scope === 'question' && issue.level_index !== undefined && issue.question_index !== undefined) {
    qExpanded[qKey(ci, issue.level_index, issue.question_index)] = true
  }
  await nextTick()
  const targetId = issue.scope === 'question' && issue.level_index !== undefined && issue.question_index !== undefined
    ? `import-q-${qKey(ci, issue.level_index, issue.question_index)}`
    : issue.scope === 'level' && issue.level_index !== undefined
      ? `import-lvl-${lKey(ci, issue.level_index)}`
      : `import-camp-${ci}`
  document.getElementById(targetId)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
}

function setOptionsText(q: ChallengeImportQuestion, text: string) {
  q.options = text.split('\n').map((item) => item.trim()).filter(Boolean)
  markDirty()
}

function setAcceptedAnswersText(q: ChallengeImportQuestion, text: string) {
  const isStrict = Boolean(q.answer_config?.strict_code)
  q.answer_config = {
    ...(q.answer_config ?? {}),
    accepted_answers: isStrict
      ? (text ? [text] : [])
      : text.split('\n').map((item) => item.trim()).filter(Boolean),
  }
  markDirty()
}

function acceptedAnswersText(q: ChallengeImportQuestion) {
  return (q.answer_config?.accepted_answers ?? []).join('\n')
}

function toggleStrictCode(q: ChallengeImportQuestion, checked: boolean) {
  q.answer_config = {
    ...(q.answer_config ?? {}),
    strict_code: checked,
    case_sensitive: checked ? true : Boolean(q.answer_config?.case_sensitive),
  }
  markDirty()
}

function toggleCaseSensitive(q: ChallengeImportQuestion, checked: boolean) {
  q.answer_config = { ...(q.answer_config ?? {}), case_sensitive: checked }
  markDirty()
}

function toggleOutputRule(q: ChallengeImportQuestion, key: 'ignore_case' | 'collapse_whitespace', checked: boolean) {
  const next = { ...(q.answer_config ?? {}) }
  if (checked) next[key] = true
  else delete next[key]
  q.answer_config = next
  markDirty()
}

function toggleFloatTolerance(q: ChallengeImportQuestion, checked: boolean) {
  const next = { ...(q.answer_config ?? {}) }
  if (checked) next.float_tolerance = '0.0001'
  else delete next.float_tolerance
  q.answer_config = next
  markDirty()
}

function setFloatTolerance(q: ChallengeImportQuestion, value: string) {
  q.answer_config = { ...(q.answer_config ?? {}), float_tolerance: value }
  markDirty()
}

function toggleStarterCode(ci: number, li: number, qi: number, q: ChallengeImportQuestion, checked: boolean) {
  const key = qKey(ci, li, qi)
  starterEnabledKeys[key] = checked
  if (!checked) q.starter_code = ''
  markDirty()
}

function addTestCase(q: ChallengeImportQuestion) {
  if (q.test_cases.length >= 20) return
  q.test_cases.push({ input: '', expected_output: '', is_hidden: false })
  markDirty()
}

function removeTestCase(q: ChallengeImportQuestion, idx: number) {
  q.test_cases.splice(idx, 1)
  markDirty()
}

function removeQuestion(ci: number, li: number, qi: number) {
  if (!preview.value) return
  preview.value.draft.campaigns[ci]?.levels[li]?.questions.splice(qi, 1)
  markDirty()
}

function removeLevel(ci: number, li: number) {
  if (!preview.value) return
  if (!window.confirm('确定从本次导入预览中移除该关卡吗？')) return
  preview.value.draft.campaigns[ci]?.levels.splice(li, 1)
  markDirty()
}

function removeCampaign(ci: number) {
  if (!preview.value) return
  const title = preview.value.draft.campaigns[ci]?.title || `主题 ${ci + 1}`
  if (!window.confirm(`确定从本次导入预览中移除闯关主题「${title}」吗？`)) return
  preview.value.draft.campaigns.splice(ci, 1)
  markDirty()
}

function onQuestionTypeChange(q: ChallengeImportQuestion) {
  if (q.question_type === 'true_false') {
    q.options = ['正确', '错误']
    if (!['正确', '错误'].includes(q.correct_answer)) q.correct_answer = '正确'
  } else if (q.question_type === 'programming') {
    q.programming_language = 'python'
    q.options = []
    q.correct_answer = ''
  }
  markDirty()
}

async function revalidate(): Promise<ChallengeImportPreview | null> {
  if (!preview.value || revalidating.value) return null
  revalidating.value = true
  errorMessage.value = ''
  try {
    const data = await challengeApi.revalidateImportDraft(preview.value.draft)
    preview.value = data
    dirty.value = false
    syncExpansionFromPreview(data)
    return data
  } catch (error) {
    errorMessage.value = errorText(error)
    return null
  } finally {
    revalidating.value = false
  }
}

async function confirmImport() {
  if (!preview.value || confirming.value || revalidating.value) return
  errorMessage.value = ''
  if (dirty.value) {
    const checked = await revalidate()
    if (!checked || !checked.can_confirm) {
      errorMessage.value = '重新校验发现仍有必须修正的错误，请先根据上方红色提示修改后再生成草稿。'
      return
    }
  }
  if (!preview.value?.can_confirm) {
    errorMessage.value = '存在阻塞错误，请先修正后再生成草稿。'
    return
  }
  confirming.value = true
  try {
    const res = await challengeApi.confirmImportDraft(preview.value.draft as ChallengeImportDraft)
    emit('imported', res)
  } catch (error) {
    errorMessage.value = errorText(error)
    await revalidate()
  } finally {
    confirming.value = false
  }
}

function resetUpload() {
  preview.value = null
  selectedFile.value = null
  dirty.value = false
  issuesOnly.value = false
  errorMessage.value = ''
  clearMaps()
  if (fileInput.value) fileInput.value.value = ''
}
</script>

<template>
  <section class="import-panel">
    <div class="card panel">
      <div class="section-heading">
        <div>
          <p class="eyebrow">CHALLENGE IMPORT</p>
          <h2>从文件一键导入闯关</h2>
          <p class="muted">
            支持一次性上传整门课的 Excel (.xlsx) 或 Markdown (.md) 文档（最多 40 个主题、100 关、500 题，单主题最高 60 关）：
            按主题拆分为多个独立草稿或汇入同一主题均可；二次检查无误后再生成草稿，由你手动发布上线。
          </p>
        </div>
        <button type="button" class="button ghost" @click="emit('cancel')">返回列表</button>
      </div>

      <p v-if="errorMessage" class="notice" role="alert">{{ errorMessage }}</p>

      <div v-if="!preview" class="upload-step">
        <div class="template-strip">
          <div>
            <strong>第一步：下载标准模板（含多主题拆分示例与填表说明）</strong>
            <small>
              Markdown 中每个一级标题（<code># 闯关：...</code>）会自动拆分为一个独立闯关主题，Excel 中用「闯关主题」列分组；
              也可只写 1 个主题包含 32 关。
            </small>
          </div>
          <div class="actions">
            <button type="button" class="button ghost" :disabled="!!downloading" @click="downloadTemplate('xlsx')">
              {{ downloading === 'xlsx' ? '下载中…' : '下载 Excel 模板 (.xlsx)' }}
            </button>
            <button type="button" class="button ghost" :disabled="!!downloading" @click="downloadTemplate('md')">
              {{ downloading === 'md' ? '下载中…' : '下载 Markdown 模板 (.md)' }}
            </button>
          </div>
        </div>

        <div class="form-grid">
          <div class="form-field">
            <label for="import-course">目标课程（解析后仍可修改）</label>
            <select id="import-course" v-model.number="uploadCourseId" @change="onUploadCourseChange">
              <option :value="0" disabled>请选择课程</option>
              <option v-for="c in courses" :key="c.id" :value="c.id">{{ c.name }}</option>
            </select>
          </div>
          <div class="form-field">
            <label for="import-class">目标班级（解析后仍可修改）</label>
            <select id="import-class" v-model.number="uploadClassId">
              <option :value="0" disabled>请选择班级</option>
              <option v-for="cls in uploadCourse?.classes ?? []" :key="cls.id" :value="cls.id">{{ cls.name }}</option>
            </select>
          </div>
          <div class="form-field full">
            <label for="import-file">第二步：上传闯关文件（.xlsx 或 .md，≤ 5 MB）</label>
            <input id="import-file" ref="fileInput" type="file" accept=".xlsx,.md,.markdown" @change="onFileChange" />
            <small v-if="selectedFile" class="muted">已选择：{{ selectedFile.name }}（{{ Math.ceil(selectedFile.size / 1024) }} KB）</small>
          </div>
          <div class="actions form-field full">
            <button type="button" class="button primary" :disabled="!selectedFile || parsing" @click="parseFile">
              {{ parsing ? '正在解析与体检…' : '解析文件并进入二次检查' }}
            </button>
            <button type="button" class="button ghost" @click="emit('cancel')">取消</button>
          </div>
        </div>
      </div>

      <div v-else class="review-step">
        <div class="summary-bar">
          <div class="summary-stats">
            <span>共 <strong>{{ preview.summary.campaign_count }}</strong> 个闯关主题</span>
            <span>共 <strong>{{ preview.summary.level_count }}</strong> 关</span>
            <span>共 <strong>{{ preview.summary.question_count }}</strong> 题（编程题 {{ preview.summary.programming_count }}）</span>
            <span class="pill" :class="preview.summary.error_count ? 'pill-err' : 'pill-ok'">
              {{ preview.summary.error_count ? `🔴 ${preview.summary.error_count} 处必改错误` : '✓ 无阻塞错误' }}
            </span>
            <span v-if="preview.summary.warning_count" class="pill pill-warn">
              🟡 {{ preview.summary.warning_count }} 条核对提醒
            </span>
            <span v-if="dirty" class="pill pill-dirty">已修改，建议点击「重新校验」</span>
          </div>
          <div class="actions">
            <button type="button" class="button ghost compact" :disabled="revalidating || confirming" @click="resetUpload">重新上传文件</button>
            <button type="button" class="button ghost compact" :disabled="revalidating || confirming" @click="revalidate">
              {{ revalidating ? '校验中…' : '重新校验' }}
            </button>
            <button type="button" class="button primary" :disabled="confirming || revalidating || (!dirty && !preview.can_confirm)" @click="confirmImport">
              {{ confirming ? '正在生成草稿…' : `确认生成 ${preview.draft.campaigns.length} 个闯关草稿（暂不上线）` }}
            </button>
          </div>
        </div>

        <div class="filter-bar">
          <div class="actions">
            <button
              type="button"
              class="button compact"
              :class="issuesOnly ? 'ghost' : 'primary'"
              @click="issuesOnly = false"
            >
              全部显示
            </button>
            <button
              type="button"
              class="button compact"
              :class="issuesOnly ? 'primary' : 'ghost'"
              :disabled="!preview.errors.length && !preview.warnings.length"
              @click="issuesOnly = true"
            >
              只看有问题（{{ preview.errors.length + preview.warnings.length }}）
            </button>
          </div>
          <div class="actions">
            <button type="button" class="button ghost compact" @click="expandAll(true)">全部展开</button>
            <button type="button" class="button ghost compact" @click="expandAll(false)">全部收起</button>
          </div>
        </div>

        <section v-if="preview.errors.length" class="issue-box err-box" role="alert">
          <h3>必须修正的问题（点击可定位并自动展开）</h3>
          <ul>
            <li v-for="(err, idx) in preview.errors" :key="`err-${idx}`">
              <button type="button" class="issue-link" @click="focusIssue(err)">
                <strong>{{ err.location }}</strong>：{{ err.message }}
              </button>
            </li>
          </ul>
        </section>

        <section v-if="preview.warnings.length" class="issue-box warn-box">
          <h3>二次检查提醒（非阻塞，建议确认）</h3>
          <ul>
            <li v-for="(warn, idx) in preview.warnings" :key="`warn-${idx}`">
              <button type="button" class="issue-link" @click="focusIssue(warn)">
                <strong>{{ warn.location }}</strong>：{{ warn.message }}
              </button>
            </li>
          </ul>
        </section>

        <section id="import-global-card" class="review-card form-grid">
          <div class="form-field full">
            <h3>1. 课程与初始班级归属（应用于本次导入的所有闯关主题）</h3>
          </div>
          <div class="form-field">
            <label>所属课程 *</label>
            <select v-model.number="preview.draft.course" @change="onDraftCourseChange">
              <option :value="0" disabled>请选择课程</option>
              <option v-for="c in courses" :key="c.id" :value="c.id">{{ c.name }}</option>
            </select>
          </div>
          <div class="form-field">
            <label>初始所属班级 *</label>
            <select v-model.number="preview.draft.learning_class" @change="markDirty">
              <option :value="0" disabled>请选择班级</option>
              <option v-for="cls in draftCourse?.classes ?? []" :key="cls.id" :value="cls.id">{{ cls.name }}</option>
            </select>
          </div>
        </section>

        <template v-for="(camp, ci) in preview.draft.campaigns" :key="`camp-${ci}`">
          <section
            v-if="shouldShowCampaign(ci)"
            :id="`import-camp-${ci}`"
            class="review-card campaign-review"
            :class="{
              'has-err': campaignAllErrorsCount(ci) > 0,
              'has-warn': campaignAllErrorsCount(ci) === 0 && campaignAllWarningsCount(ci) > 0,
            }"
          >
            <header class="camp-head">
              <div class="camp-head-title" @click="campExpanded[ci] = !campExpanded[ci]">
                <span class="camp-index">主题 {{ ci + 1 }}</span>
                <div>
                  <h3>{{ camp.title || '未命名闯关主题' }}</h3>
                  <small>
                    {{ camp.levels.length }} 关 · {{ campaignQuestionCount(camp) }} 道题
                    <template v-if="camp.knowledge_point"> · 已关联知识点</template>
                    <template v-else> · 待选知识点</template>
                    <template v-if="camp.source_ref"> · {{ camp.source_ref }}</template>
                  </small>
                </div>
              </div>
              <div class="actions">
                <span v-if="campaignAllErrorsCount(ci)" class="pill pill-err">{{ campaignAllErrorsCount(ci) }} 错误</span>
                <span v-else-if="campaignAllWarningsCount(ci)" class="pill pill-warn">{{ campaignAllWarningsCount(ci) }} 提醒</span>
                <span v-else class="pill pill-ok">正常</span>
                <button type="button" class="button ghost compact" @click="campExpanded[ci] = !campExpanded[ci]">
                  {{ campExpanded[ci] ? '收起主题' : '展开核对' }}
                </button>
                <button
                  v-if="preview.draft.campaigns.length > 1"
                  type="button"
                  class="button danger compact"
                  @click="removeCampaign(ci)"
                >
                  移除主题
                </button>
              </div>
            </header>

            <ul v-if="campaignDirectErrors(ci).length" class="inline-issues err-text">
              <li v-for="(err, ei) in campaignDirectErrors(ci)" :key="ei">🔴 {{ err.message }}</li>
            </ul>
            <ul v-if="campaignDirectWarnings(ci).length" class="inline-issues warn-text">
              <li v-for="(warn, wi) in campaignDirectWarnings(ci)" :key="wi">🟡 {{ warn.message }}</li>
            </ul>

            <div v-if="campExpanded[ci]" class="camp-body">
              <div class="form-grid camp-meta">
                <div class="form-field">
                  <label>闯关主题 *</label>
                  <input v-model="camp.title" maxlength="160" @input="markDirty" />
                </div>
                <div class="form-field">
                  <label>二星分数</label>
                  <input v-model="camp.two_star_score" type="number" min="0" max="100" step="0.01" @input="markDirty" />
                </div>
                <div class="form-field">
                  <label>三星分数</label>
                  <input v-model="camp.three_star_score" type="number" min="0" max="100" step="0.01" @input="markDirty" />
                </div>
                <CourseCatalogSelector
                  :model-value="camp.knowledge_point ?? 0"
                  :course-id="preview.draft.course"
                  @update:model-value="camp.knowledge_point = $event || null; markDirty()"
                />
                <div class="form-field full">
                  <label>故事情境 / 说明</label>
                  <textarea v-model="camp.story" rows="2" @input="markDirty" />
                </div>
              </div>

              <div class="level-stack">
                <template v-for="(level, li) in camp.levels" :key="`lvl-${ci}-${li}`">
                  <article
                    v-if="shouldShowLevel(ci, li)"
                    :id="`import-lvl-${lKey(ci, li)}`"
                    class="level-review"
                    :class="{
                      'has-err': levelAllErrorsCount(ci, li) > 0,
                      'has-warn': levelAllErrorsCount(ci, li) === 0 && levelAllWarningsCount(ci, li) > 0,
                    }"
                  >
                    <header class="level-head">
                      <div class="level-head-title" @click="lvlExpanded[lKey(ci, li)] = !lvlExpanded[lKey(ci, li)]">
                        <h4>第 {{ level.order }} 关 · {{ level.title || '未命名关卡' }}</h4>
                        <small>{{ level.questions.length }} 道题 · 通关线 {{ level.pass_score }}% · 满星 {{ level.points_reward }} 积分</small>
                      </div>
                      <div class="actions">
                        <span v-if="levelAllErrorsCount(ci, li)" class="pill pill-err">{{ levelAllErrorsCount(ci, li) }} 错误</span>
                        <span v-else-if="levelAllWarningsCount(ci, li)" class="pill pill-warn">{{ levelAllWarningsCount(ci, li) }} 提醒</span>
                        <span v-else class="pill pill-ok">正常</span>
                        <button type="button" class="button ghost compact" @click="lvlExpanded[lKey(ci, li)] = !lvlExpanded[lKey(ci, li)]">
                          {{ lvlExpanded[lKey(ci, li)] ? '收起关卡' : '展开关卡' }}
                        </button>
                        <button type="button" class="button danger compact" @click="removeLevel(ci, li)">移除本关</button>
                      </div>
                    </header>

                    <ul v-if="levelDirectErrors(ci, li).length" class="inline-issues err-text">
                      <li v-for="(err, ei) in levelDirectErrors(ci, li)" :key="ei">🔴 {{ err.message }}</li>
                    </ul>
                    <ul v-if="levelDirectWarnings(ci, li).length" class="inline-issues warn-text">
                      <li v-for="(warn, wi) in levelDirectWarnings(ci, li)" :key="wi">🟡 {{ warn.message }}</li>
                    </ul>

                    <div v-if="lvlExpanded[lKey(ci, li)]" class="level-body">
                      <div class="form-grid level-meta">
                        <div class="form-field"><label>关卡顺序</label><input v-model.number="level.order" type="number" min="1" @input="markDirty" /></div>
                        <div class="form-field"><label>关卡名称 *</label><input v-model="level.title" maxlength="160" @input="markDirty" /></div>
                        <div class="form-field"><label>通关分数</label><input v-model="level.pass_score" type="number" min="0" max="100" step="0.01" @input="markDirty" /></div>
                        <div class="form-field"><label>满星积分</label><input v-model.number="level.points_reward" type="number" min="0" @input="markDirty" /></div>
                        <div class="form-field full"><label>关卡说明</label><input v-model="level.story" @input="markDirty" /></div>
                      </div>

                      <ol class="import-q-list">
                        <template v-for="(q, qi) in level.questions" :key="`q-${ci}-${li}-${qi}`">
                          <li
                            v-if="shouldShowQuestion(ci, li, qi)"
                            :id="`import-q-${qKey(ci, li, qi)}`"
                            class="import-q-item"
                            :class="{
                              'has-err': questionErrors(ci, li, qi).length,
                              'has-warn': !questionErrors(ci, li, qi).length && questionWarnings(ci, li, qi).length,
                            }"
                          >
                            <div class="q-row-head">
                              <div class="q-row-title" @click="qExpanded[qKey(ci, li, qi)] = !qExpanded[qKey(ci, li, qi)]">
                                <span class="q-badge">{{ typeLabel(q.question_type) }}</span>
                                <strong>{{ qi + 1 }}. {{ q.prompt || '（未填写题干）' }}</strong>
                                <small>{{ q.points }} 分<template v-if="q.source_ref"> · {{ q.source_ref }}</template></small>
                              </div>
                              <div class="actions">
                                <span v-if="questionErrors(ci, li, qi).length" class="pill pill-err">{{ questionErrors(ci, li, qi).length }} 错误</span>
                                <span v-else-if="questionWarnings(ci, li, qi).length" class="pill pill-warn">{{ questionWarnings(ci, li, qi).length }} 提醒</span>
                                <span v-else class="pill pill-ok">正常</span>
                                <button type="button" class="button ghost compact" @click="qExpanded[qKey(ci, li, qi)] = !qExpanded[qKey(ci, li, qi)]">
                                  {{ qExpanded[qKey(ci, li, qi)] ? '收起' : '核对/编辑' }}
                                </button>
                                <button type="button" class="button danger compact" @click="removeQuestion(ci, li, qi)">删除</button>
                              </div>
                            </div>

                            <ul v-if="questionErrors(ci, li, qi).length" class="inline-issues err-text">
                              <li v-for="(err, ei) in questionErrors(ci, li, qi)" :key="ei">🔴 {{ err.message }}</li>
                            </ul>
                            <ul v-if="questionWarnings(ci, li, qi).length" class="inline-issues warn-text">
                              <li v-for="(warn, wi) in questionWarnings(ci, li, qi)" :key="wi">🟡 {{ warn.message }}</li>
                            </ul>

                            <div v-if="qExpanded[qKey(ci, li, qi)]" class="q-editor form-grid">
                              <div class="form-field">
                                <label>题型</label>
                                <select v-model="q.question_type" @change="onQuestionTypeChange(q)">
                                  <option value="single_choice">单选题</option>
                                  <option value="multiple_choice">多选题</option>
                                  <option value="true_false">判断题</option>
                                  <option value="fill_blank">填空题</option>
                                  <option value="short_answer">简答题</option>
                                  <option value="programming">Python 编程题</option>
                                </select>
                              </div>
                              <div class="form-field">
                                <label>分值</label>
                                <input v-model="q.points" type="number" min="0.01" step="0.01" @input="markDirty" />
                              </div>
                              <div class="form-field full">
                                <label>题干 *</label>
                                <textarea v-model="q.prompt" rows="3" @input="markDirty" />
                              </div>

                              <template v-if="['single_choice', 'multiple_choice'].includes(q.question_type)">
                                <div class="form-field full">
                                  <label>选项（每行一个，2~8 项）</label>
                                  <textarea :value="q.options.join('\n')" rows="4" @input="setOptionsText(q, ($event.target as HTMLTextAreaElement).value)" />
                                </div>
                                <div v-if="q.question_type === 'single_choice'" class="form-field full">
                                  <label>正确答案</label>
                                  <select v-model="q.correct_answer" @change="markDirty">
                                    <option value="" disabled>请选择正确选项</option>
                                    <option v-for="opt in q.options" :key="opt" :value="opt">{{ opt }}</option>
                                  </select>
                                </div>
                                <div v-else class="form-field full">
                                  <label>正确选项（每行一个，至少 2 个）</label>
                                  <textarea :value="acceptedAnswersText(q)" rows="3" @input="setAcceptedAnswersText(q, ($event.target as HTMLTextAreaElement).value)" />
                                </div>
                              </template>

                              <div v-else-if="q.question_type === 'true_false'" class="form-field">
                                <label>正确答案</label>
                                <select v-model="q.correct_answer" @change="markDirty">
                                  <option value="正确">正确</option>
                                  <option value="错误">错误</option>
                                </select>
                              </div>

                              <div v-else-if="['fill_blank', 'short_answer'].includes(q.question_type)" class="form-field full">
                                <label>{{ q.answer_config?.strict_code ? '标准代码片段（严格匹配缩进与换行）' : '可接受答案（每行一个）' }}</label>
                                <PythonCodeEditor
                                  v-if="q.answer_config?.strict_code"
                                  :model-value="acceptedAnswersText(q)"
                                  min-height="130px"
                                  aria-label="标准代码片段"
                                  @update:model-value="setAcceptedAnswersText(q, $event)"
                                />
                                <textarea v-else :value="acceptedAnswersText(q)" rows="3" @input="setAcceptedAnswersText(q, ($event.target as HTMLTextAreaElement).value)" />
                                <div class="check-row">
                                  <label><input type="checkbox" :checked="Boolean(q.answer_config?.strict_code)" @change="toggleStrictCode(q, ($event.target as HTMLInputElement).checked)" /> 代码片段格式（按文本严格匹配）</label>
                                  <label v-if="!q.answer_config?.strict_code"><input type="checkbox" :checked="Boolean(q.answer_config?.case_sensitive)" @change="toggleCaseSensitive(q, ($event.target as HTMLInputElement).checked)" /> 区分英文大小写</label>
                                </div>
                              </div>

                              <template v-else-if="q.question_type === 'programming'">
                                <div class="form-field full">
                                  <label class="starter-toggle">
                                    <input
                                      type="checkbox"
                                      :checked="Boolean(starterEnabledKeys[qKey(ci, li, qi)])"
                                      @change="toggleStarterCode(ci, li, qi, q, ($event.target as HTMLInputElement).checked)"
                                    />
                                    为学生预置起始代码框架（学生答题时直接可见，切勿填写标准答案）
                                  </label>
                                  <template v-if="starterEnabledKeys[qKey(ci, li, qi)]">
                                    <p class="starter-warn">⚠️ 注意：下方内容会直接预填进学生代码框，请只写 import 或 TODO 挖空框架！标准答案请写在「答案解析」中（交卷后展示）。</p>
                                    <PythonCodeEditor
                                      v-model="q.starter_code"
                                      min-height="130px"
                                      placeholder="# 仅填写学生可见的起始骨架，切勿填完整答案&#10;import jieba&#10;&#10;def solve(text):&#10;    # TODO: 请在此补全代码&#10;    pass"
                                      aria-label="学生初始代码框架"
                                      @update:model-value="markDirty"
                                    />
                                  </template>
                                </div>

                                <div class="form-field full">
                                  <label>编程输出判分规则</label>
                                  <div class="check-row">
                                    <label><input type="checkbox" :checked="Boolean(q.answer_config?.ignore_case)" @change="toggleOutputRule(q, 'ignore_case', ($event.target as HTMLInputElement).checked)" /> 忽略大小写</label>
                                    <label><input type="checkbox" :checked="Boolean(q.answer_config?.collapse_whitespace)" @change="toggleOutputRule(q, 'collapse_whitespace', ($event.target as HTMLInputElement).checked)" /> 合并行内空白</label>
                                    <label><input type="checkbox" :checked="q.answer_config?.float_tolerance !== undefined" @change="toggleFloatTolerance(q, ($event.target as HTMLInputElement).checked)" /> 允许浮点误差</label>
                                    <label v-if="q.answer_config?.float_tolerance !== undefined">
                                      误差 ≤ <input class="tol-input" :value="q.answer_config?.float_tolerance" @input="setFloatTolerance(q, ($event.target as HTMLInputElement).value)" />
                                    </label>
                                  </div>
                                </div>

                                <div class="form-field full">
                                  <div class="case-head">
                                    <label>测试用例（可选；期望输出留空则仅校验无报错且有非空输出）</label>
                                    <button type="button" class="button ghost compact" :disabled="q.test_cases.length >= 20" @click="addTestCase(q)">添加用例</button>
                                  </div>
                                  <article v-for="(tc, ti) in q.test_cases" :key="ti" class="case-card">
                                    <textarea v-model="tc.input" rows="2" placeholder="标准输入（可选）" @input="markDirty" />
                                    <textarea v-model="tc.expected_output" rows="2" placeholder="期望输出（可选，留空仅校验无报错且非空输出）" @input="markDirty" />
                                    <label><input v-model="tc.is_hidden" type="checkbox" @change="markDirty" /> 隐藏用例</label>
                                    <button type="button" class="button danger compact" @click="removeTestCase(q, ti)">移除</button>
                                  </article>
                                </div>
                              </template>

                              <div class="form-field full">
                                <label>答案解析（交卷后展示给学生；编程题参考代码可填在这里）</label>
                                <textarea v-model="q.explanation" rows="3" @input="markDirty" />
                              </div>
                            </div>
                          </li>
                        </template>
                      </ol>
                    </div>
                  </article>
                </template>
              </div>
            </div>
          </section>
        </template>

        <div class="bottom-bar">
          <small class="muted">
            确认后将创建 {{ preview.draft.campaigns.length }} 个「草稿」状态闯关，不会立刻对学生开放；
            你可在列表逐个复核知识点、试运行编程题后，再按教学进度分别点击「发布班级」。
          </small>
          <div class="actions">
            <button type="button" class="button ghost" :disabled="revalidating || confirming" @click="revalidate">
              {{ revalidating ? '校验中…' : '重新校验' }}
            </button>
            <button type="button" class="button primary" :disabled="confirming || revalidating || (!dirty && !preview.can_confirm)" @click="confirmImport">
              {{ confirming ? '正在生成草稿…' : `确认生成 ${preview.draft.campaigns.length} 个闯关草稿` }}
            </button>
          </div>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.import-panel { width: 100%; }
.section-heading { display: flex; align-items: start; justify-content: space-between; gap: 16px; margin-bottom: 20px; }
.section-heading h2 { margin: 4px 0 6px; }
.template-strip { display: flex; align-items: center; justify-content: space-between; gap: 16px; flex-wrap: wrap; padding: 16px; margin-bottom: 18px; border: 1px solid #d9e4f5; border-radius: 12px; background: #f6f9ff; }
.template-strip strong, .template-strip small { display: block; }
.template-strip small { margin-top: 4px; color: #5b6d85; }
.summary-bar { display: flex; align-items: center; justify-content: space-between; gap: 14px; flex-wrap: wrap; padding: 14px 16px; margin-bottom: 12px; border: 1px solid #dbe4f0; border-radius: 12px; background: #f8fafd; }
.summary-stats { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; font-size: 13px; }
.filter-bar { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; margin-bottom: 14px; }
.pill { display: inline-flex; align-items: center; padding: 4px 10px; border-radius: 999px; font-size: 12px; font-weight: 700; }
.pill-ok { background: #e6f7ee; color: #166a42; }
.pill-err { background: #ffecef; color: #a6243d; }
.pill-warn { background: #fff5e3; color: #9a5b0c; }
.pill-dirty { background: #eef1ff; color: #4658c7; }
.issue-box { padding: 14px 16px; margin-bottom: 14px; border-radius: 12px; }
.err-box { border: 1px solid #f4c2cb; background: #fff6f7; color: #982138; }
.warn-box { border: 1px solid #f3dca8; background: #fffbf0; color: #87500b; }
.issue-box h3 { margin: 0 0 8px; font-size: 14px; }
.issue-box ul { margin: 0; padding-left: 18px; display: grid; gap: 4px; max-height: 220px; overflow-y: auto; }
.issue-link { padding: 0; border: 0; background: none; color: inherit; text-align: left; cursor: pointer; font: inherit; font-size: 13px; }
.issue-link:hover { text-decoration: underline; }
.review-card { padding: 18px; margin-bottom: 16px; border: 1px solid #e1e8f2; border-radius: 14px; background: #fff; }
.review-card h3 { margin: 0 0 4px; font-size: 16px; }
.campaign-review.has-err { border-color: #f0b6c1; }
.campaign-review.has-warn { border-color: #f0d79e; }
.camp-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.camp-head-title { flex: 1; min-width: 220px; display: flex; align-items: center; gap: 12px; cursor: pointer; }
.camp-index { padding: 4px 10px; border-radius: 8px; background: #edf2ff; color: #364fc7; font-size: 12px; font-weight: 800; white-space: nowrap; }
.camp-body { margin-top: 16px; padding-top: 16px; border-top: 1px solid #e7edf5; }
.camp-meta { margin-bottom: 16px; }
.level-stack { display: grid; gap: 12px; }
.level-review { padding: 14px 16px; border: 1px solid #e1e8f2; border-radius: 12px; background: #f9fbfe; }
.level-review.has-err { border-color: #f0b6c1; background: #fff9fa; }
.level-review.has-warn { border-color: #f0d79e; background: #fffdf6; }
.level-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.level-head-title { flex: 1; min-width: 200px; cursor: pointer; }
.level-head-title h4 { margin: 0 0 2px; font-size: 15px; }
.level-body { margin-top: 14px; padding-top: 14px; border-top: 1px dashed #d8e1ee; }
.level-meta { margin-bottom: 14px; }
.import-q-list { list-style: none; margin: 0; padding: 0; display: grid; gap: 10px; }
.import-q-item { padding: 12px 14px; border: 1px solid #e2e8f2; border-radius: 12px; background: #fff; }
.import-q-item.has-err { border-color: #f0b6c1; background: #fff9fa; }
.import-q-item.has-warn { border-color: #f0d79e; background: #fffdf6; }
.q-row-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.q-row-title { flex: 1; min-width: 200px; display: flex; align-items: baseline; gap: 8px; flex-wrap: wrap; cursor: pointer; }
.q-badge { padding: 2px 8px; border-radius: 6px; background: #ebf0fb; color: #3d52b3; font-size: 11px; font-weight: 700; }
.inline-issues { list-style: none; margin: 8px 0 0; padding: 0; display: grid; gap: 3px; font-size: 12px; }
.err-text { color: #a6243d; }
.warn-text { color: #94570b; }
.q-editor { margin-top: 12px; padding-top: 12px; border-top: 1px dashed #d8e1ee; }
.check-row { display: flex; align-items: center; gap: 14px; flex-wrap: wrap; margin-top: 8px; font-size: 13px; }
.check-row label, .starter-toggle { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; font-weight: 600; }
.check-row input[type=checkbox], .starter-toggle input { width: auto; }
.tol-input { width: 100px !important; padding: 5px 8px !important; }
.starter-warn { margin: 8px 0; padding: 9px 12px; border-radius: 9px; background: #fff0f2; color: #a3263d; font-size: 12px; font-weight: 700; }
.case-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 8px; }
.case-card { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; padding: 10px; margin-bottom: 8px; border: 1px solid #dfe6f0; border-radius: 10px; background: #fff; }
.case-card textarea { font-family: ui-monospace, SFMono-Regular, Consolas, monospace; min-height: 60px; }
.bottom-bar { display: flex; align-items: center; justify-content: space-between; gap: 14px; flex-wrap: wrap; padding-top: 12px; border-top: 1px solid #e3eaf2; }
.compact { padding: 6px 10px; font-size: 12px; }
@media (max-width: 680px) { .case-card { grid-template-columns: 1fr; } }
</style>
