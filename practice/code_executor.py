import json
import os
import shutil
import subprocess
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path

from django.conf import settings
from core.resource_locks import ResourceBusy, single_process_group_slot


class SandboxUnavailable(RuntimeError):
    pass


class CodeExecutionError(RuntimeError):
    pass


class CodeExecutorBusy(RuntimeError):
    pass


_CONTAINER_RUNNER = r'''
import contextlib
import io
import json
import sys
import traceback

payload = json.loads(sys.stdin.read())
limit = payload.get("output_limit", 8000)


class LimitedOutput(io.StringIO):
    overflow = False

    def write(self, text):
        # Allow print() to terminate an exactly full answer with a newline.
        remaining = limit - self.tell()
        if len(text) > remaining and not (len(text) == remaining + 1 and text.endswith("\n")):
            self.overflow = True
            if remaining > 0:
                super().write(text[:remaining])
            raise OverflowError("output limit")
        return super().write(text)


try:
    compiled = compile(payload["source"], "submission.py", "exec")
except SyntaxError as exc:
    error = {"stdout": "", "stderr": "".join(traceback.format_exception_only(exc)),
             "error_line": exc.lineno}
    print(json.dumps({"results": [error] * len(payload["cases"])}, ensure_ascii=False))
    sys.exit(0)
results = []
for case in payload.get("cases", []):
    stdin = io.StringIO(case.get("input", ""))
    stdout = LimitedOutput()
    stderr = LimitedOutput()
    error_line = None
    diagnostic = ""
    try:
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            old_stdin = sys.stdin
            sys.stdin = stdin
            try:
                exec(compiled, {"__name__": "__main__"})
            finally:
                sys.stdin = old_stdin
    except BaseException as exc:
        frames = traceback.extract_tb(exc.__traceback__)
        error_line = next((f.lineno for f in reversed(frames) if f.filename == "submission.py"), None)
        if not (stdout.overflow or stderr.overflow):
            diagnostic = "".join(traceback.format_exception(exc, limit=-8))[-limit:]
    error = stderr.getvalue()
    if stdout.overflow or stderr.overflow:
        error = f"输出超过 {limit} 个字符，请减少打印内容或检查循环。"
    elif diagnostic:
        error = (error + diagnostic)[-limit:]
    results.append({"stdout": stdout.getvalue()[:limit], "stderr": error[:limit], "error_line": error_line})
print(json.dumps({"results": results}, ensure_ascii=False))
'''


def _docker_command():
    command = getattr(settings, 'CODE_EXECUTOR_COMMAND', 'docker')
    resolved = shutil.which(command)
    if not resolved:
        raise SandboxUnavailable('未找到 Docker，编程题判题环境不可用')
    return resolved


def check_judge_capacity():
    if not settings.CODE_EXECUTOR_ENABLED:
        raise SandboxUnavailable('编程题判题环境未启用')
    try:
        for line in Path('/proc/meminfo').read_text(encoding='ascii').splitlines():
            if line.startswith('MemAvailable:') and int(line.split()[1]) < 200 * 1024:
                raise CodeExecutorBusy('服务器可用内存不足，请稍后重试')
    except OSError:
        # Local development on non-Linux platforms still uses Docker limits.
        pass


_BUILTIN_STOPWORDS_PATH = Path(__file__).resolve().parent / 'data' / 'cn_stopwords.txt'


def _builtin_datasets():
    try:
        if _BUILTIN_STOPWORDS_PATH.is_file():
            return [{'filename': 'cn_stopwords.txt', 'content': _BUILTIN_STOPWORDS_PATH.read_text(encoding='utf-8')}]
    except OSError:
        pass
    return []


@contextmanager
def _mounted_dataset_dir(datasets):
    merged = {item['filename']: item['content'] for item in _builtin_datasets()}
    for item in (datasets or []):
        filename = Path(str(item.get('filename', ''))).name
        if not filename or filename in {'.', '..'}:
            continue
        merged[filename] = str(item.get('content', ''))
    if not merged:
        yield None
        return
    base_dir = Path(settings.RESOURCE_LOCK_DIR) / 'datasets'
    base_dir.mkdir(parents=True, exist_ok=True)
    if os.name != 'nt':
        try:
            os.chmod(base_dir, 0o755)
        except OSError:
            pass
    mount_dir = Path(tempfile.mkdtemp(prefix='data-', dir=str(base_dir)))
    try:
        for filename, content in merged.items():
            target = mount_dir / filename
            target.write_text(content, encoding='utf-8')
            if os.name != 'nt':
                os.chmod(target, 0o444)
        if os.name != 'nt':
            os.chmod(mount_dir, 0o555)
        yield str(mount_dir)
    finally:
        if os.name != 'nt':
            try:
                os.chmod(mount_dir, 0o700)
                for child in mount_dir.iterdir():
                    os.chmod(child, 0o600)
            except OSError:
                pass
        shutil.rmtree(mount_dir, ignore_errors=True)


def _execute_python_cases_unlocked(*, source, cases, datasets=None):
    check_judge_capacity()
    if not isinstance(source, str) or not source.strip():
        raise CodeExecutionError('请提交 Python 代码')
    if len(source) > getattr(settings, 'CODE_EXECUTOR_MAX_SOURCE_CHARS', 20000):
        raise CodeExecutionError('代码长度超过限制')

    image = getattr(settings, 'CODE_EXECUTOR_IMAGE', 'python:3.12-alpine')
    cpu_limit = str(getattr(settings, 'CODE_EXECUTOR_CPUS', '0.5')).strip().lower()
    memory_limit = str(getattr(settings, 'CODE_EXECUTOR_MEMORY', '64m')).strip() or '64m'
    memory_swap = str(getattr(settings, 'CODE_EXECUTOR_MEMORY_SWAP', '')).strip() or memory_limit
    pids_limit = str(getattr(settings, 'CODE_EXECUTOR_PIDS_LIMIT', '64')).strip() or '64'
    tmpfs_size = str(getattr(settings, 'CODE_EXECUTOR_TMPFS_SIZE', '32m')).strip() or '32m'
    timeout = getattr(settings, 'CODE_EXECUTOR_TOTAL_TIMEOUT', 8)
    output_limit = getattr(settings, 'CODE_EXECUTOR_MAX_OUTPUT_CHARS', 8000)
    docker = _docker_command()
    container_name = f'companion-judge-{uuid.uuid4().hex}'
    resource_limits = ['--memory', memory_limit, '--pids-limit', pids_limit]
    if memory_swap.lower() not in {'none', 'off'}:
        resource_limits.extend(['--memory-swap', memory_swap])
    if cpu_limit not in {'', '0', 'none', 'off'}:
        resource_limits.extend(['--cpus', cpu_limit])
    with _mounted_dataset_dir(datasets) as dataset_dir:
        volume_args = ['-v', f'{dataset_dir}:/data:ro'] if dataset_dir else []
        command = [
            docker, 'run', '--rm', '--name', container_name,
            '--network', 'none', '--read-only',
            *resource_limits,
            *volume_args,
            '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
            '--user', '65534:65534', '--workdir', '/tmp',
            '--tmpfs', f'/tmp:rw,noexec,nosuid,size={tmpfs_size}',
            '-e', 'OPENBLAS_NUM_THREADS=1',
            '-e', 'OMP_NUM_THREADS=1',
            '-e', 'MKL_NUM_THREADS=1',
            '-e', 'NUMEXPR_NUM_THREADS=1',
            '-e', 'MPLCONFIGDIR=/tmp/matplotlib',
            '-i', image, 'python', '-I', '-c', _CONTAINER_RUNNER,
        ]
        try:
            completed = subprocess.run(
                command,
                input=json.dumps({'source': source, 'cases': cases, 'output_limit': output_limit}, ensure_ascii=False),
                capture_output=True,
                text=True,
                encoding='utf-8',
                errors='replace',
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            subprocess.run(
                [docker, 'kill', container_name], capture_output=True, timeout=3, check=False,
            )
            raise CodeExecutionError('运行超时') from exc
        except OSError as exc:
            raise SandboxUnavailable('无法连接编程题判题环境') from exc

    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout).strip()
        if completed.returncode in (125, 126, 127) or 'docker daemon' in detail.lower() or 'pipe' in detail.lower():
            raise SandboxUnavailable('Docker 未启动，编程题判题环境不可用')
        if completed.returncode == 137:
            raise CodeExecutionError(f'程序内存超出限制（{memory_limit}）或被强制终止，请检查是否存在大数据死循环')
        raise CodeExecutionError((detail or '容器执行失败')[:output_limit])
    try:
        result = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise CodeExecutionError('判题容器返回了无效结果') from exc
    raw_results = result.get('results') if isinstance(result, dict) else None
    if not isinstance(raw_results, list) or len(raw_results) != len(cases):
        raise CodeExecutionError('判题容器返回的测试结果数量异常')
    if not all(
        isinstance(item, dict) and isinstance(item.get('stdout'), str)
        and isinstance(item.get('stderr'), str) for item in raw_results
    ):
        raise CodeExecutionError('判题容器返回了无效测试结果')
    if any(len(item['stdout']) > output_limit for item in raw_results):
        raise CodeExecutionError('判题容器返回的输出超过限制')
    return [
        {
            'stdout': item['stdout'],
            'stderr': item['stderr'][:output_limit],
            **({'error_line': item['error_line']} if type(item.get('error_line')) is int
               and 1 <= item['error_line'] <= source.count('\n') + 1 else {}),
        }
        for item in raw_results
    ]


def execute_python_cases(*, source, cases, datasets=None):
    wait_seconds = getattr(settings, 'CODE_EXECUTOR_QUEUE_WAIT', 1)
    try:
        with single_process_group_slot('code-executor', timeout=wait_seconds):
            return _execute_python_cases_unlocked(source=source, cases=cases, datasets=datasets)
    except ResourceBusy as exc:
        raise CodeExecutorBusy('判题服务繁忙，请稍后重试') from exc
    except OSError as exc:
        raise SandboxUnavailable('判题服务暂时不可用，请联系管理员') from exc


def execute_python(*, source, stdin, datasets=None):
    from .models import JudgeJob
    if JudgeJob.objects.filter(state__in=['queued', 'running']).exists():
        raise CodeExecutorBusy('服务器正在处理正式提交，请先用浏览器试运行或稍后重试')
    kwargs = {'source': source, 'cases': [{'input': stdin}]}
    if datasets:
        kwargs['datasets'] = datasets
    return execute_python_cases(**kwargs)[0]
