import { onBeforeUnmount, ref } from 'vue'
import { ApiError, request } from './client'
import { useAuthStore } from '../stores/auth'

type Receipt<T> =
  | { state: 'queued'; position: number }
  | { state: 'running' }
  | { state: 'done'; attempt: T }
  | { state: 'failed'; error: string }

function newToken() {
  // crypto.randomUUID is unavailable on HTTP classroom deployments.
  const hex = Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, '0')).join('')
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join('-')
}

export function useJudge<T>() {
  const auth = useAuthStore()
  const queueStatus = ref('')
  const key = (path: string) => 'judge:' + auth.user?.id + path
  const pending = (path: string) => sessionStorage.getItem(key(path))
  let stopped = false
  onBeforeUnmount(() => { stopped = true })

  async function submit(path: string, answers: Record<string, string | string[]>) {
    const storageKey = key(path)
    const previous = pending(path)
    const token = previous ?? newToken()
    sessionStorage.setItem(storageKey, token)
    const statusPath = '/programming/jobs/' + token + '/'
    queueStatus.value = previous ? '正在恢复判分进度…' : '正在提交…'
    let post = !previous
    let failures = 0
    const deadline = Date.now() + 35 * 60_000
    try {
      while (!stopped && Date.now() < deadline) {
        let receipt: Receipt<T>
        try {
          receipt = post
            ? await request<Receipt<T>>(path, { method: 'POST', body: JSON.stringify({ answers, judge_token: token }) })
            : await request<Receipt<T>>(statusPath, { cache: 'no-store' })
          failures = 0
        } catch (error) {
          if (error instanceof ApiError && ((error.status >= 400 && error.status < 500)
            || error.code === 'code_sandbox_unavailable')) {
            if (post || error.status === 404) sessionStorage.removeItem(storageKey)
            throw error
          }
          if (++failures >= 4) break
          post = false
          queueStatus.value = '连接中断，正在查询提交结果…'
          await new Promise(resolve => setTimeout(resolve, failures * 1500))
          continue
        }
        // During a rolling update an older backend may still return a synchronous attempt.
        if (post && 'result_details' in receipt) {
          sessionStorage.removeItem(storageKey)
          return receipt as unknown as T
        }
        post = false
        if (receipt.state === 'failed' || receipt.state === 'done') {
          sessionStorage.removeItem(storageKey)
          if (receipt.state === 'failed') throw new ApiError(receipt.error, 'judge_failed', 409)
          return receipt.attempt
        }
        const position = receipt.state === 'queued' ? receipt.position : 0
        queueStatus.value = position ? '排队第 ' + position + ' 位' : '服务器判分中…'
        const interval = document.hidden ? 8000 : Math.min(6000, 1200 + position * 250)
        await new Promise(resolve => setTimeout(resolve, interval))
      }
      throw new ApiError('暂时无法获取结果，重新打开题目可继续查询。', 'judge_pending', 0)
    } finally {
      queueStatus.value = ''
    }
  }
  return { queueStatus, pending, submit }
}
