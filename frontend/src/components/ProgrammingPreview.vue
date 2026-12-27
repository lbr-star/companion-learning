<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ApiError } from '../api/client'
import { previewProgram, type ProgrammingTestCase, type OutputRules, type PreviewResult, type TestResult } from '../api/practice'
import PythonCodeEditor from './PythonCodeEditor.vue'

const props = defineProps<{
  cases: ProgrammingTestCase[]
  disabled: boolean
  existing: boolean
  ownerType?: 'practice' | 'challenge'
  questionId?: number | null
}>()
const rules = defineModel<OutputRules>({ required: true })
const reference = ref('')
const editor = ref<InstanceType<typeof PythonCodeEditor>>()
const running = ref(false)
const feedback = ref('')
const result = ref<PreviewResult>()
const selectedError = ref<TestResult>()
const lastFailed = ref(rules.value.preview_failed)
const pending = ref(rules.value.preview_pending ?? false)
const failed = computed(() => result.value?.test_results.filter(test => !test.passed).map(test => test.index) ?? [])
let revision = 0

function clearResult() {
  revision++
  result.value = undefined
  selectedError.value = undefined
  feedback.value = ''
}

watch(reference, clearResult, { flush: 'sync' })
watch([() => props.cases, rules], () => {
  if (props.existing || lastFailed.value || running.value) pending.value = true
  lastFailed.value = undefined
  clearResult()
}, { deep: true, flush: 'sync' })

function locate(test: TestResult) {
  selectedError.value = test
  editor.value?.jumpToLine(test.error_line)
}

function toggleTolerance(event: Event) {
  if ((event.target as HTMLInputElement).checked) rules.value.float_tolerance = '0.0001'
  else delete rules.value.float_tolerance
}

function validRules() {
  const value = rules.value.float_tolerance
  if (value === undefined || (Number(value) > 0 && Number(value) < 10000 && /^\d+(?:\.\d{1,12})?$/.test(value))) return true
  feedback.value = '请填写大于 0、小于 10000 的普通小数，最多 12 位小数。'
  return false
}

async function run() {
  if (props.disabled || running.value || !validRules()) return
  if (!reference.value.trim()) { feedback.value = '请先填写参考代码。'; return }
  if (props.cases.length > 20) { feedback.value = '最多配置 20 个测试用例。'; return }
  const version = revision
  running.value = true
  feedback.value = ''
  result.value = undefined
  selectedError.value = undefined
  try {
    const data = await previewProgram(reference.value, props.cases, rules.value, {
      owner_type: props.ownerType,
      question_id: props.questionId,
    })
    if (version !== revision) { feedback.value = '试运行期间配置已更改，请重新运行。'; return }
    result.value = data
    selectedError.value = data.test_results.find(test => test.error)
    lastFailed.value = failed.value
    pending.value = false
  } catch (error) {
    if (error instanceof ApiError) {
      const detail = Object.values(error.details)[0]
      feedback.value = Array.isArray(detail) ? String(detail[0]) : error.message
    } else feedback.value = '试运行失败，请重试。'
  } finally { running.value = false }
}

function confirmSave() {
  if (running.value) { feedback.value = '请等待试运行结束再保存。'; return false }
  if (!validRules()) return false
  if (failed.value.length) return window.confirm('用例 ' + failed.value.join('、') + ' 未通过，发布前请检查。仍要保存题目吗？参考代码不会保存。')
  if (reference.value.trim() && !result.value) return window.confirm('当前参考代码或用例尚未验证，保存后参考代码将清空。继续保存吗？')
  return true
}

function rulesToSave(): OutputRules {
  const config = { ...rules.value }
  delete config.preview_pending
  delete config.preview_failed
  if (pending.value) config.preview_pending = true
  else if (lastFailed.value?.length) config.preview_failed = lastFailed.value
  return config
}
defineExpose({ confirmSave, rulesToSave })
</script>

<template>
  <section class="preview form-field full" aria-label="编程题判分和试运行">
    <h3>输出判分规则</h3>
    <div class="rules">
      <label><input v-model="rules.ignore_case" type="checkbox" :disabled="disabled" />忽略大小写</label>
      <label><input v-model="rules.collapse_whitespace" type="checkbox" :disabled="disabled" />合并行内空白</label>
      <label><input type="checkbox" :checked="rules.float_tolerance !== undefined" :disabled="disabled" @change="toggleTolerance" />允许浮点误差</label>
      <label v-if="rules.float_tolerance !== undefined">绝对误差 ≤
        <input v-model="rules.float_tolerance" type="text" inputmode="decimal" maxlength="17" required :disabled="disabled" />
      </label>
    </div>
    <small>默认忽略行尾空白和末尾空行。合并空白会忽略行首缩进，保留换行。误差只用于按空白分隔的数字。</small>
    <h3>教师试运行</h3>
    <small v-if="pending" class="fail">用例或判分规则已修改，请重新试运行。保存后仍会在发布前提醒。</small>
    <small v-else-if="!result && lastFailed?.length" class="fail">上次试运行用例 {{ lastFailed.join('、') }} 未通过，重新验证通过并保存后将清除提醒。</small>
    <small>参考代码仅供本次验证，不保存、不发给学生。学生可见的代码请填在初始模板中。</small>
    <PythonCodeEditor ref="editor" v-model="reference" min-height="160px" aria-label="教师参考代码"
      placeholder="# 输入参考代码，按 Ctrl+Enter 运行所有用例" :disabled="disabled || running"
      :error-line="selectedError?.error_line" :error-text="selectedError?.error" @run="run" />
    <div class="controls">
      <button type="button" class="button primary" :disabled="disabled || running" @click="run">
        {{ running ? '正在验证…' : props.cases.length ? '运行全部用例' : '试运行验证' }}
      </button>
      <span role="status" v-if="result" :class="{ fail: failed.length }">通过 {{ result.passed_tests }}/{{ result.total_tests }}
        <template v-if="failed.length"> · 请在发布前检查用例 {{ failed.join('、') }}</template>
      </span>
    </div>
    <p v-if="feedback" class="fail" role="alert">{{ feedback }}</p>
    <details v-for="test in result?.test_results" :key="test.index" :open="!test.passed">
      <summary :class="{ fail: !test.passed }">用例 {{ test.index }}{{ test.hidden ? '（隐藏）' : '' }} · {{ test.passed ? '通过' : '未通过' }}</summary>
      <div class="comparison">
        <div>输入<pre>{{ test.input || '（空）' }}</pre></div>
        <div>期望输出<pre>{{ test.expected_output || '（仅校验运行无报错且有非空输出）' }}</pre></div>
        <div>实际输出<pre>{{ test.actual_output || '（空）' }}</pre></div>
      </div>
      <button v-if="test.error_line" type="button" class="button ghost" @click="locate(test)">定位第 {{ test.error_line }} 行</button>
      <small v-if="!test.passed && !test.error" class="fail">{{ test.expected_output ? '输出与期望不符，请核对数值、空格和换行。' : '程序运行无报错，但未产生非空输出（请使用 print 输出结果）。' }}</small>
      <pre v-if="test.error" class="fail">{{ test.error }}</pre>
    </details>
  </section>
</template>

<style scoped>
.preview { min-width: 0; padding: 16px; border: 1px solid #dce3ee; border-radius: 12px; background: #f8fafc; gap: 12px; }
h3, p { margin: 0; font-size: 14px; }
small { color: #52627a; line-height: 1.6; }
.controls, .rules, .rules label { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; font-size: 13px; }
.rules label { gap: 5px; }
.rules input[type=checkbox] { width: 16px; height: 16px; margin: 0; }
.rules input[type=text] { width: 112px; padding: 6px; }
details { min-width: 0; border-top: 1px solid #dce3ee; padding-top: 10px; font-size: 13px; }
summary, [role=status] { color: #087457; font-weight: 700; }
summary { cursor: pointer; }
.comparison { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(140px, 100%), 1fr)); gap: 8px; margin-top: 12px; }
pre { white-space: pre-wrap; overflow-wrap: anywhere; max-height: 150px; overflow: auto; background: white; padding: 8px; margin: 6px 0; }
.fail { color: #ac203c; }
</style>
