#!/usr/bin/env bash
set -euo pipefail

release_archive="${1:?release archive path is required}"
release_name="${2:?release name is required}"
app_root="/srv/companion/current"
backup_root="/srv/companion/releases/$release_name"
environment_file="/etc/companion/companion.env"
app_backup="$backup_root/code.tar.gz"
database_backup="$backup_root/database.sql.gz"

if [[ ! -f "$release_archive" ]]; then
  echo "Release archive not found: $release_archive" >&2
  exit 1
fi

tar -tzf "$release_archive" >/dev/null
mkdir -p "$backup_root"
umask 077

tar --exclude='*/__pycache__' \
  --exclude='.zhipu-api-key' \
  --exclude='.siliconflow-api-key' \
  --exclude='.django-secret-key' \
  --exclude='.ai-provider' \
  --exclude='.zhipu-model' \
  --exclude='.siliconflow-model' \
  -C "$app_root" -czf "$app_backup" \
  accounts classes courses config frontend/src frontend/dist README.md agent.md
tar -tzf "$app_backup" >/dev/null

set -a
# shellcheck disable=SC1090
source "$environment_file"
set +a
: "${DJANGO_DB_NAME:?DJANGO_DB_NAME is required}"
: "${DJANGO_DB_USER:?DJANGO_DB_USER is required}"
: "${DJANGO_DB_PASSWORD:?DJANGO_DB_PASSWORD is required}"

MYSQL_PWD="$DJANGO_DB_PASSWORD" mysqldump \
  --host="${DJANGO_DB_HOST:-127.0.0.1}" \
  --port="${DJANGO_DB_PORT:-3306}" \
  --user="$DJANGO_DB_USER" \
  --single-transaction --quick --routines --triggers --no-tablespaces \
  "$DJANGO_DB_NAME" | gzip -c > "$database_backup"
gzip -t "$database_backup"
database_bytes="$(gzip -cd "$database_backup" | wc -c)"
if (( database_bytes < 1024 )); then
  echo "Database backup is unexpectedly small: $database_bytes bytes" >&2
  exit 1
fi

trap 'systemctl start companion >/dev/null 2>&1 || true' EXIT
systemctl stop companion
tar -xzf "$release_archive" -C "$app_root"
chown -R companion:companion \
  "$app_root/accounts" "$app_root/classes" "$app_root/courses" "$app_root/config" \
  "$app_root/frontend/src" "$app_root/frontend/dist" \
  "$app_root/README.md" "$app_root/agent.md"

cd "$app_root"
/srv/companion/venv/bin/python manage.py check
/srv/companion/venv/bin/python manage.py migrate --noinput
/srv/companion/venv/bin/python manage.py collectstatic --noinput
chown -R companion:companion "$app_root/staticfiles"

systemctl start companion
systemctl is-active --quiet companion
for attempt in {1..15}; do
  if curl --fail --silent http://127.0.0.1:8000/api/v1/health/ >/dev/null; then
    break
  fi
  if (( attempt == 15 )); then
    echo "Application did not become healthy after restart" >&2
    exit 1
  fi
  sleep 1
done
curl --fail --silent --show-error http://127.0.0.1:8000/api/v1/ready/ >/dev/null
/srv/companion/venv/bin/python manage.py shell -c \
  "from accounts.models import AccountProfile; from courses.models import KnowledgePoint; from django.urls import reverse; assert reverse('api-teacher-password-reset', kwargs={'profile_id': 1}) == '/api/v1/admin/teacher-applications/1/reset-password/'; assert reverse('api-course-catalog', kwargs={'course_id': 1}) == '/api/v1/courses/1/catalog/'; assert not AccountProfile.objects.filter(must_change_password=True).exists(); assert not KnowledgePoint.objects.filter(task__isnull=True).exists(); print('Password policy and three-level course catalog verified')"

trap - EXIT
echo "Release complete: $release_name"
echo "Application backup: $app_backup"
echo "Database backup: $database_backup"
