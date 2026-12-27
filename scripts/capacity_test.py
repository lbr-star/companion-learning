#!/usr/bin/env python3
import argparse
import concurrent.futures
import http.cookiejar
import json
import random
import statistics
import threading
import time
import urllib.error
import urllib.request


class Session:
    def __init__(self, base_url):
        self.base_url = base_url.rstrip('/')
        self.cookies = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cookies))

    def csrf_token(self):
        for cookie in self.cookies:
            if cookie.name == 'csrftoken':
                return cookie.value
        return ''

    def request(self, method, path, payload=None, timeout=15):
        body = json.dumps(payload).encode('utf-8') if payload is not None else None
        headers = {'Accept': 'application/json'}
        if body is not None:
            headers['Content-Type'] = 'application/json'
        if method not in {'GET', 'HEAD'}:
            headers['X-CSRFToken'] = self.csrf_token()
        request = urllib.request.Request(
            f'{self.base_url}{path}', data=body, headers=headers, method=method,
        )
        started = time.perf_counter()
        try:
            with self.opener.open(request, timeout=timeout) as response:
                status = response.status
                result = json.loads(response.read().decode('utf-8'))
        except urllib.error.HTTPError as exc:
            status = exc.code
            error_body = exc.read().decode('utf-8', errors='replace')
            try:
                result = json.loads(error_body)
            except json.JSONDecodeError:
                result = {'success': False, 'error': {'code': 'non_json_error'}}
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            status = 0
            result = {
                'success': False,
                'error': {
                    'code': 'network_error',
                    'message': str(exc),
                },
            }
        return status, result, (time.perf_counter() - started) * 1000

    def login(self, username, password):
        self.request('GET', '/api/v1/auth/csrf/')
        return self.request('POST', '/api/v1/auth/login/', {
            'username': username, 'password': password,
        })


def percentile(values, percent):
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int((len(ordered) - 1) * percent)))
    return ordered[index]


def main():
    parser = argparse.ArgumentParser(description='40-student capacity acceptance test')
    parser.add_argument('--base-url', required=True)
    parser.add_argument('--password', default='CapacityTest!2026')
    parser.add_argument('--students', type=int, default=40)
    parser.add_argument('--active-users', type=int, default=20)
    parser.add_argument('--ramp-seconds', type=float, default=60)
    parser.add_argument('--duration-seconds', type=float, default=900)
    parser.add_argument('--username-prefix', default='cap')
    parser.add_argument('--ai-burst', type=int, default=0)
    parser.add_argument('--classroom', action='store_true',
                        help='Rotate all students across readers, include preview tasks and spread 40 submissions over 12s')
    args = parser.parse_args()

    sessions = []
    login_results = []
    login_lock = threading.Lock()

    def login_student(index):
        if args.ramp_seconds:
            time.sleep(args.ramp_seconds * (index - 1) / max(args.students - 1, 1))
        session = Session(args.base_url)
        result = session.login(f'{args.username_prefix}_student_{index:02d}', args.password)
        with login_lock:
            login_results.append((index, *result))
            if result[0] == 200:
                sessions.append((index, session))

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.students) as pool:
        list(pool.map(login_student, range(1, args.students + 1)))

    if len(sessions) != args.students:
        failures = [
            {
                'username': f'{args.username_prefix}_student_{index:02d}',
                'status': status,
                'error': body.get('error', {}),
            }
            for index, status, body, _latency in login_results
            if status != 200
        ]
        raise SystemExit(f'Only {len(sessions)}/{args.students} users logged in; failures={failures}')

    sample = sessions[0][1]
    assignment_data = sample.request('GET', '/api/v1/assignments/')[1]['data']['items'][0]
    practice_data = sample.request('GET', '/api/v1/practices/')[1]['data']['items'][0]
    attendance_data = sample.request('GET', '/api/v1/attendance/sessions/')[1]['data']['items'][0]
    questions = sample.request(
        'GET', f"/api/v1/practices/{practice_data['id']}/questions/",
    )[1]['data']
    question_id = questions[0]['id']

    reads = []
    student_preview = []
    teacher_preview = []
    read_errors = []
    stop_at = time.monotonic() + args.duration_seconds
    read_paths = (
        '/api/v1/assignments/', '/api/v1/practices/',
        '/api/v1/attendance/sessions/', '/api/v1/analytics/overview/',
    )

    if args.classroom:
        read_paths += ('/api/v1/auth/me/', '/api/v1/courses/', '/api/v1/prestudy/tasks/')
        teacher = Session(args.base_url)
        assert teacher.login(f'{args.username_prefix}_teacher', args.password)[0] == 200

        def teacher_reads():
            while time.monotonic() < stop_at:
                status, _, latency = teacher.request('GET', '/api/v1/prestudy/tasks/?grouped=1&page_size=100')
                reads.append(latency)
                teacher_preview.append(latency)
                if status != 200:
                    read_errors.append(status)
                time.sleep(2)
        threading.Thread(target=teacher_reads, daemon=True).start()

    def read_worker(index):
        pool_sessions = sessions[index::args.active_users] if args.classroom else [sessions[index]]
        turn = 0
        while time.monotonic() < stop_at:
            session = pool_sessions[turn % len(pool_sessions)][1]
            turn += 1
            path = random.choice(read_paths)
            status, _body, latency = session.request('GET', path)
            if path == '/api/v1/prestudy/tasks/':
                student_preview.append(latency)
            reads.append(latency)
            if status != 200:
                read_errors.append(status)
            time.sleep(random.uniform(1.5, 2.5) if args.classroom else random.uniform(0.5, 1.5))

    active_sessions = sessions[:min(args.active_users, len(sessions))]
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(active_sessions)) as pool:
        list(pool.map(read_worker, range(len(active_sessions))))

    writes = []
    write_errors = []

    def burst_worker(item):
        _index, session = item
        if args.classroom:
            time.sleep((_index - 1) * 0.3)
        operations = (
            ('POST', f"/api/v1/attendance/sessions/{attendance_data['id']}/check-in/", {}),
            ('POST', f"/api/v1/practices/{practice_data['id']}/submit/", {
                'answers': {str(question_id): '正确'},
            }),
            ('POST', f"/api/v1/assignments/{assignment_data['id']}/submit/", {
                'content': '40 人容量验收文本提交',
            }),
        )
        for method, path, payload in operations:
            status, body, latency = session.request(method, path, payload)
            writes.append(latency)
            if status != 200:
                write_errors.append((status, body.get('error', {}).get('code', 'unknown')))

    burst_start = time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.students) as pool:
        list(pool.map(burst_worker, sessions))
    burst_seconds = time.monotonic() - burst_start

    ai_results = []
    ai_health_status = None
    if args.ai_burst:
        ai_count = min(args.ai_burst, len(sessions))

        def ai_worker(item):
            index, session = item
            return session.request('POST', '/api/v1/ai/questions/', {
                'course_id': practice_data['course_id'],
                'question': f'容量验收请求 {index}：请用一句话说明学习需要循序渐进。',
            }, timeout=70)

        with concurrent.futures.ThreadPoolExecutor(max_workers=ai_count) as pool:
            futures = [pool.submit(ai_worker, item) for item in sessions[:ai_count]]
            time.sleep(0.2)
            ai_health_status = Session(args.base_url).request('GET', '/api/v1/health/')[0]
            ai_results = [future.result() for future in futures]

    ai_statuses = [item[0] for item in ai_results]
    ai_error_codes = [
        item[1].get('error', {}).get('code', '') for item in ai_results if item[0] != 201
    ]
    ai_valid = (
        not ai_results
        or (
            ai_health_status == 200
            and any(status == 201 for status in ai_statuses)
            and all(
                status == 201 or (status == 429 and code in {'ai_busy', 'rate_limited'})
                for status, code in zip(ai_statuses, [
                    item[1].get('error', {}).get('code', '') for item in ai_results
                ])
            )
        )
    )

    total_requests = len(reads) + len(writes)
    total_errors = len(read_errors) + len(write_errors)
    report = {
        'logged_in': len(sessions),
        'burst_seconds': round(burst_seconds, 2),
        'student_preview_p95_ms': round(percentile(student_preview, 0.95), 1),
        'teacher_preview_p95_ms': round(percentile(teacher_preview, 0.95), 1),
        'read_requests': len(reads),
        'read_p95_ms': round(percentile(reads, 0.95), 1),
        'write_requests': len(writes),
        'write_p95_ms': round(percentile(writes, 0.95), 1),
        'error_rate_percent': round(total_errors * 100 / max(total_requests, 1), 2),
        'read_errors': read_errors[:10],
        'write_errors': write_errors[:10],
        'mean_ms': round(statistics.mean(reads + writes), 1) if total_requests else 0,
        'ai_burst': {
            'requested': len(ai_results),
            'succeeded': ai_statuses.count(201),
            'busy_or_limited': sum(1 for status in ai_statuses if status == 429),
            'other_statuses': [status for status in ai_statuses if status not in {201, 429}],
            'error_codes': ai_error_codes,
            'health_during_burst': ai_health_status,
        },
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    passed = (
        report['read_p95_ms'] <= 800
        and report['write_p95_ms'] <= 1500
        and report['error_rate_percent'] < 1
        and ai_valid
    )
    raise SystemExit(0 if passed else 1)


if __name__ == '__main__':
    main()
