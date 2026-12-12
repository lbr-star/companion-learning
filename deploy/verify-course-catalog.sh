#!/usr/bin/env bash
set -euo pipefail

set -a
# shellcheck disable=SC1091
source /etc/companion/companion.env
set +a

cd /srv/companion/current
/srv/companion/venv/bin/python manage.py check
/srv/companion/venv/bin/python manage.py showmigrations courses
/srv/companion/venv/bin/python manage.py shell -c "from courses.models import Course, CourseSection, CourseTask, KnowledgePoint; points=KnowledgePoint.objects.order_by('course_id','task__section__order','task__order','order'); assert not points.filter(task__isnull=True).exists(); print('CATALOG_COUNTS', Course.objects.count(), CourseSection.objects.count(), CourseTask.objects.count(), points.count()); print('CATALOG_CODES', list(points.values_list('id','code')[:20]))"
curl --fail --silent --show-error http://127.0.0.1:8000/api/v1/health/
echo
curl --fail --silent --show-error http://127.0.0.1:8000/api/v1/ready/
echo
curl --fail --silent ${PUBLIC_BASE_URL:-http://127.0.0.1}/login/ | grep -q 'index-Bb16jWq8.js'
echo 'PUBLIC_FRONTEND=verified'
curl --silent --show-error --output /dev/null --write-out 'CATALOG_ENDPOINT_HTTP=%{http_code}\n' ${PUBLIC_BASE_URL:-http://127.0.0.1}/api/v1/courses/1/catalog/
systemctl is-active companion
systemctl show companion -p NRestarts -p MemoryCurrent --no-pager
journalctl -u companion --since=-10min --no-pager -p warning
