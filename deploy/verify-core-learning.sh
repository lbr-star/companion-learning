#!/usr/bin/env bash
set -euo pipefail

set -a
# shellcheck disable=SC1091
source /etc/companion/companion.env
set +a

cd /srv/companion/current
/srv/companion/venv/bin/python manage.py check
/srv/companion/venv/bin/python manage.py showmigrations courses prestudy practice
/srv/companion/venv/bin/python manage.py shell -c "from prestudy.models import PreviewTask; from practice.models import Practice; invalid_preview=PreviewTask.objects.filter(status='published').filter(knowledge_point__isnull=True).count()+PreviewTask.objects.filter(status='published', knowledge_point__task__isnull=True).count()+PreviewTask.objects.filter(status='published', knowledge_point__is_published=False).count(); invalid_practice=Practice.objects.filter(status='published').filter(knowledge_point__isnull=True).count()+Practice.objects.filter(status='published', knowledge_point__task__isnull=True).count()+Practice.objects.filter(status='published', knowledge_point__is_published=False).count()+Practice.objects.filter(status='published', questions__isnull=True).distinct().count(); assert invalid_preview == 0, f'Invalid published previews: {invalid_preview}'; assert invalid_practice == 0, f'Invalid published practices: {invalid_practice}'; print('CORE_LEARNING_COUNTS', {'previews': PreviewTask.objects.count(), 'practices': Practice.objects.count()})"
curl --fail --silent --show-error http://127.0.0.1:8000/api/v1/health/ >/dev/null
curl --fail --silent --show-error http://127.0.0.1:8000/api/v1/ready/ >/dev/null
curl --fail --silent --show-error http://127.0.0.1:8000/prestudy/ >/dev/null
curl --fail --silent --show-error http://127.0.0.1:8000/practice/ >/dev/null
systemctl is-active --quiet companion
echo "Core learning verification complete"
