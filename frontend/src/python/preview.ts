import { onBeforeUnmount, ref } from 'vue'
import { ApiError } from '../api/client'
import type { PracticeCodeOutput } from '../api/practice'
import cnStopwordsText from './cn_stopwords.txt?raw'
import workerSource from './preview.worker.js?raw'

// The Python/JS bridge must never have the site's origin, cookies or storage.
// Only the static bootstrap is HTML. Student text travels via structured clone.
const bootstrap = `<!doctype html>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline' 'wasm-unsafe-eval' https://cdn.jsdelivr.net/pyodide/v0.27.7/full/; worker-src blob:; connect-src https://cdn.jsdelivr.net/pyodide/v0.27.7/full/">
<script>
addEventListener('message', event => {
  if (event.source !== parent) return
  const { script, source, stdin, datasets } = event.data
  const port = event.ports[0]
  const fail = () => port.postMessage({phase:'unavailable'})
  try {
    const worker = new Worker(URL.createObjectURL(new Blob([script], {type:'text/javascript'})))
    worker.onerror = fail
    worker.onmessage = e => {
      port.postMessage(e.data)
      if (['done', 'unavailable'].includes(e.data?.phase)) worker.terminate()
    }
    worker.onmessageerror = fail
    port.onmessage = () => worker.terminate()
    worker.postMessage({source, stdin, datasets})
  } catch { fail() }
}, {once:true})
</script>`

export function usePythonPreview() {
  const serverTrial = ref(false)
  const trialStatus = ref('')
  let cancel: (() => void) | undefined
  onBeforeUnmount(() => cancel?.())

  function preview(
    source: string,
    stdin: string,
    server: () => Promise<PracticeCodeOutput>,
    datasets?: { filename: string; content: string }[],
  ) {
    if (serverTrial.value) {
      trialStatus.value = '服务器运行中…'
      return server()
    }
    cancel?.()
    trialStatus.value = '加载浏览器 Python 环境，首次运行需要下载…'
    return new Promise<PracticeCodeOutput>((resolve, reject) => {
      const frame = document.createElement('iframe')
      const { port1, port2 } = new MessageChannel()
      let started = false
      let timer = window.setTimeout(() => finish(), 45000)
      function finish(output?: PracticeCodeOutput) {
        clearTimeout(timer)
        port1.postMessage('stop')
        port1.close()
        frame.remove()
        cancel = undefined
        if (output) resolve(output)
        else reject(new ApiError('浏览器 Python 环境加载失败，请检查网络或选择服务器试运行。', 'preview_unavailable', 0))
      }
      cancel = () => finish({ stdout: '', stderr: '已停止本次试运行。' })
      frame.hidden = true
      frame.sandbox.add('allow-scripts')
      frame.srcdoc = bootstrap
      frame.onload = () => {
        const merged = [{ filename: 'cn_stopwords.txt', content: cnStopwordsText }, ...(datasets ?? [])]
        frame.contentWindow?.postMessage(
          { script: workerSource, source, stdin, datasets: merged }, '*', [port2],
        )
      }
      port1.onmessage = ({ data }) => {
        if (data?.phase === 'packages' && !started) {
          trialStatus.value = '正在加载数据分析库…'
        } else if (data?.phase === 'running' && !started) {
          started = true
          trialStatus.value = '浏览器运行中…'
          clearTimeout(timer)
          timer = window.setTimeout(() => finish({ stdout: '', stderr: '运行超过 10 秒，已停止。请检查循环。' }), 10000)
        } else if (data?.phase === 'done' && typeof data.output?.stdout === 'string'
          && typeof data.output?.stderr === 'string') {
          const { stdout, stderr, error_line } = data.output
          const tip = stderr.includes('ModuleNotFoundError') ? '浏览器缺少此模块，可选择服务器试运行。\n' : ''
          finish({ stdout: stdout.slice(0, 8000), stderr: tip + stderr.slice(-8000),
            error_line: Number.isInteger(error_line) ? error_line : undefined })
        } else finish()
      }
      document.body.appendChild(frame)
    })
  }
  return { serverTrial, trialStatus, preview, stopPreview: () => cancel?.() }
}
