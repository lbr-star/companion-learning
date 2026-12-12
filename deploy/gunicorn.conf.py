bind = '127.0.0.1:8000'
worker_class = 'gthread'
workers = 2
threads = 2
timeout = 60
graceful_timeout = 20
keepalive = 5
# Classroom load can exceed 1,000 requests in about a minute. Recycling at that
# cadence resets otherwise healthy in-flight upstream connections. Keep a
# leak-safety recycle, but well beyond a normal 15-minute class burst; systemd's
# MemoryMax remains the hard memory guardrail.
max_requests = 12000
max_requests_jitter = 1000
preload_app = True
accesslog = '-'
errorlog = '-'
capture_output = True
