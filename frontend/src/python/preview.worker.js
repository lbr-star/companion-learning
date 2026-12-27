// Loaded as text into an opaque-origin sandbox. Each run gets a fresh interpreter.
const base = 'https://cdn.jsdelivr.net/pyodide/v0.27.7/full/'
self.onmessage = async ({ data: { source, stdin, datasets } }) => {
  try {
    importScripts(base + 'pyodide.js')
    const py = await loadPyodide({ indexURL: base })
    const imports = py.runPython('from pyodide.code import find_imports\nfind_imports')
    const packages = new Set(['numpy', 'pandas'])
    let modules = []
    try {
      modules = imports(source).toJs().filter(name => packages.has(name))
    } catch {
      // compile() below reports syntax errors with the original line number.
    }
    if (modules.length) {
      self.postMessage({ phase: 'packages', modules })
      await py.loadPackage(modules)
    }
    if (Array.isArray(datasets) && datasets.length) {
      py.FS.mkdirTree('/data')
      for (const item of datasets) {
        if (item && typeof item.filename === 'string' && typeof item.content === 'string') {
          py.FS.writeFile('/data/' + item.filename, item.content, { encoding: 'utf8' })
        }
      }
    }
    self.postMessage({ phase: 'running' })
    py.globals.set('_source', source)
    py.globals.set('_stdin', stdin)
    const result = py.runPython(String.raw`
import io, contextlib, traceback, sys, json
class Output(io.StringIO):
    overflow = False
    def write(self, text):
        if self.tell() + len(text) > 8000:
            if self.tell() == 8000 and text == "\n":
                return 1
            self.overflow = True
            raise OverflowError("output limit")
        return super().write(text)

out, err = Output(), Output()
line, diagnostic = None, ""
sys.stdin = io.StringIO(_stdin)
try:
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        exec(compile(_source, "submission.py", "exec"), {"__name__": "__main__"})
except BaseException as exc:
    frames = traceback.extract_tb(exc.__traceback__)
    line = getattr(exc, "lineno", None) or next((f.lineno for f in reversed(frames) if f.filename == "submission.py"), None)
    diagnostic = "".join(traceback.format_exception(exc, limit=-8))[-8000:]
error = (err.getvalue() + diagnostic)[-8000:]
if out.overflow or err.overflow:
    error = "输出超过 8000 个字符，请减少打印内容或检查循环。"
json.dumps(dict(stdout=out.getvalue()[:8000], stderr=error, error_line=line))
`)
    self.postMessage({ phase: 'done', output: JSON.parse(result) })
  } catch {
    self.postMessage({ phase: 'unavailable' })
  }
}
