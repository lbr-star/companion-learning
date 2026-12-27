<script setup lang="ts">
import { computed, ref } from 'vue'
import type { Attempt } from '../api/practice'

const props = defineProps<{
  questionId: number
  attempts: Attempt[]
  disabled?: boolean
}>()

const emit = defineEmits<{ (e: 'load-code', code: string): void }>()

const open = ref(false)
const selectedId = ref<number | null>(null)

const records = computed(() => {
  const key = String(props.questionId)
  return props.attempts
    .map((attempt) => {
      const code = attempt.answers?.[key]
      if (typeof code !== 'string' || !code.trim()) return null
      const detail = attempt.result_details?.find((item) => item.question_id === props.questionId)
      return {
        id: attempt.id,
        attempt_number: attempt.attempt_number,
        percentage: attempt.percentage,
        passed: detail ? detail.correct : attempt.passed,
        awarded: detail?.awarded,
        points: detail?.points,
        submitted_at: attempt.submitted_at,
        code,
      }
    })
    .filter((item): item is NonNullable<typeof item> => item !== null)
    .sort((a, b) => b.attempt_number - a.attempt_number)
})

const bestRecord = computed(() => {
  if (!records.value.length) return null
  return [...records.value].sort((a, b) => {
    const scoreDiff = Number(b.awarded ?? b.percentage) - Number(a.awarded ?? a.percentage)
    if (scoreDiff !== 0) return scoreDiff
    return b.attempt_number - a.attempt_number
  })[0] ?? null
})

const activeRecord = computed(() => {
  if (!records.value.length) return null
  return records.value.find((item) => item.id === selectedId.value) ?? records.value[0] ?? null
})

function formatDate(value: string) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return new Intl.DateTimeFormat('zh-CN', {
    month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
  }).format(date)
}

function loadCode(code: string, label: string) {
  if (props.disabled) return
  if (!window.confirm(`确定将「${label}」的代码载入当前编辑器吗？当前未提交的修改将被覆盖。`)) return
  emit('load-code', code)
}
</script>

<template>
  <div v-if="records.length" class="code-history">
    <div class="ch-bar">
      <button type="button" class="button ghost compact" @click="open = !open">
        {{ open ? '收起历史代码' : `历史提交代码 (${records.length})` }}
      </button>
      <button
        v-if="bestRecord && !disabled"
        type="button"
        class="button ghost compact"
        @click="loadCode(bestRecord.code, `第 ${bestRecord.attempt_number} 次 · 最高分`)"
      >
        载入最高分代码（{{ bestRecord.awarded !== undefined ? `${bestRecord.awarded}/${bestRecord.points}分` : `${bestRecord.percentage}%` }}）
      </button>
    </div>

    <div v-if="open && activeRecord" class="ch-drawer">
      <div class="ch-tabs">
        <button
          v-for="rec in records"
          :key="rec.id"
          type="button"
          class="ch-tab"
          :class="{ active: rec.id === activeRecord.id }"
          @click="selectedId = rec.id"
        >
          第 {{ rec.attempt_number }} 次 ·
          {{ rec.awarded !== undefined ? `${rec.awarded}/${rec.points}分` : `${rec.percentage}%` }}
          <span v-if="bestRecord?.id === rec.id" class="best-tag">最高</span>
        </button>
      </div>
      <div class="ch-meta">
        <span>
          提交时间：{{ formatDate(activeRecord.submitted_at) }} ·
          <strong :class="activeRecord.passed ? 'pass-text' : 'fail-text'">
            {{ activeRecord.passed ? '已通过' : '未通过' }}
          </strong>
        </span>
        <button
          v-if="!disabled"
          type="button"
          class="button primary compact"
          @click="loadCode(activeRecord.code, `第 ${activeRecord.attempt_number} 次提交`)"
        >
          载入到编辑器
        </button>
      </div>
      <pre class="ch-code">{{ activeRecord.code }}</pre>
    </div>
  </div>
</template>

<style scoped>
.code-history { margin-top: 4px; }
.ch-bar { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.ch-drawer { margin-top: 8px; padding: 10px 12px; border: 1px solid #d9e3f0; border-radius: 10px; background: #fbfcfe; }
.ch-tabs { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 8px; }
.ch-tab { padding: 4px 10px; border: 1px solid #d5dfec; border-radius: 999px; background: #fff; color: #475a75; font-size: 12px; cursor: pointer; }
.ch-tab.active { border-color: #4c64d8; background: #4c64d8; color: #fff; }
.best-tag { margin-left: 4px; padding: 1px 5px; border-radius: 4px; background: #fff3cd; color: #8a5300; font-size: 10px; font-weight: 700; }
.ch-tab.active .best-tag { background: rgba(255, 255, 255, 0.22); color: #fff; }
.ch-meta { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; margin-bottom: 8px; font-size: 12px; color: #5b6d85; }
.pass-text { color: #166a42; }
.fail-text { color: #a3263d; }
.ch-code { margin: 0; max-height: 240px; overflow: auto; padding: 10px; border-radius: 8px; background: #15202b; color: #edf5f7; font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 12px; line-height: 1.5; white-space: pre; }
.compact { padding: 5px 10px; font-size: 12px; }
</style>
