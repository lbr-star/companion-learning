import { onBeforeUnmount, reactive } from 'vue'
import { useAuthStore } from '../stores/auth'

function formatTime(date: Date) {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
}

export function useCodeDrafts(scope: 'practice' | 'challenge') {
  const auth = useAuthStore()
  const status = reactive<Record<number, string>>({})
  const timers = new Map<number, number>()

  function storageKey(questionId: number) {
    return `companion:code-draft:${auth.user?.id ?? 'anon'}:${scope}:${questionId}`
  }

  function loadDraft(questionId: number, starterCode = '') {
    try {
      const saved = localStorage.getItem(storageKey(questionId))
      if (saved !== null) {
        status[questionId] = '已恢复本地草稿'
        return saved
      }
    } catch {
      // Ignore storage failures in restricted browser modes.
    }
    status[questionId] = ''
    return starterCode
  }

  function saveDraft(questionId: number, code: string) {
    const existing = timers.get(questionId)
    if (existing) window.clearTimeout(existing)
    timers.set(questionId, window.setTimeout(() => {
      timers.delete(questionId)
      try {
        localStorage.setItem(storageKey(questionId), code)
        status[questionId] = `已自动保存 ${formatTime(new Date())}`
      } catch {
        status[questionId] = '本地草稿保存失败（存储空间不足）'
      }
    }, 400))
  }

  function resetDraft(questionId: number, starterCode = '') {
    const existing = timers.get(questionId)
    if (existing) {
      window.clearTimeout(existing)
      timers.delete(questionId)
    }
    try {
      localStorage.removeItem(storageKey(questionId))
    } catch {
      // Ignore storage errors.
    }
    status[questionId] = starterCode ? '已恢复初始模板' : '已清空代码'
    return starterCode
  }

  onBeforeUnmount(() => {
    for (const timer of timers.values()) window.clearTimeout(timer)
    timers.clear()
  })

  return { draftStatus: status, loadDraft, saveDraft, resetDraft }
}
