#!/usr/bin/env bash
set -euo pipefail

release_archive="${1:?release archive path is required}"
release_name="${2:?release name is required}"
app_root="/srv/companion/current"
backup_root="/srv/companion/releases/$release_name"
environment_file="/etc/companion/companion.env"
app_backup="$backup_root/code.tar.gz"
database_backup="$backup_root/database.sql.gz"

if [[ "$app_root" != "/srv/companion/current" || ! -d "$app_root" ]]; then
  echo "Unexpected application root: $app_root" >&2
  exit 1
fi
if [[ ! -f "$release_archive" ]]; then
  echo "Release archive not found: $release_archive" >&2
  exit 1
fi
if [[ -e "$backup_root" ]]; then
  echo "Release backup already exists: $backup_root" >&2
  exit 1
fi

tar -tzf "$release_archive" >/dev/null
install -d -m 700 "$backup_root"
umask 077
tar -C "$app_root" -czf "$app_backup" \
  attendance/services.py prestudy/services.py practice/services.py \
  challenge/services.py classes/services.py config/settings.py config/urls.py \
  frontend/dist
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

cd "$app_root"
before_counts="$(/srv/companion/venv/bin/python manage.py shell -c \
  "from django.contrib.auth import get_user_model; from classes.models import LearningClass,Enrollment; from courses.models import Course,KnowledgePoint; from attendance.models import AttendanceRecord,AttendanceBadgeAward; from prestudy.models import PreviewRecord; from practice.models import Attempt; from challenge.models import ChallengeAttempt; print(':'.join(map(str,[get_user_model().objects.count(),LearningClass.objects.count(),Enrollment.objects.count(),Course.objects.count(),KnowledgePoint.objects.count(),AttendanceRecord.objects.count(),AttendanceBadgeAward.objects.count(),PreviewRecord.objects.count(),Attempt.objects.count(),ChallengeAttempt.objects.count()])))" \
  | tail -n 1)"
echo "Business counts before migration: $before_counts"

deployed=0
rollback() {
  status=$?
  if (( status != 0 && deployed == 1 )); then
    echo "Release failed; restoring previous code package" >&2
    systemctl stop companion >/dev/null 2>&1 || true
    if [[ "$app_root" == "/srv/companion/current" ]]; then
      rm -rf -- "$app_root/badges"
    fi
    tar -xzf "$app_backup" -C "$app_root" || true
    chown -R companion:companion \
      "$app_root/attendance" "$app_root/prestudy" "$app_root/practice" \
      "$app_root/challenge" "$app_root/classes" "$app_root/config" \
      "$app_root/frontend/dist" || true
    systemctl start companion >/dev/null 2>&1 || true
  fi
  exit "$status"
}
trap rollback EXIT

systemctl stop companion
deployed=1
tar -xzf "$release_archive" -C "$app_root"
chown -R companion:companion \
  "$app_root/badges" "$app_root/attendance" "$app_root/prestudy" \
  "$app_root/practice" "$app_root/challenge" "$app_root/classes" \
  "$app_root/config" "$app_root/frontend/dist" "$app_root/deploy/release-badge-system.sh"
find "$app_root/badges" -type d -exec chmod 750 {} +
find "$app_root/badges" -type f -exec chmod 640 {} +
find "$app_root/frontend/dist" -type d -exec chmod 755 {} +
find "$app_root/frontend/dist" -type f -exec chmod 644 {} +

cd "$app_root"
/srv/companion/venv/bin/python manage.py check
/srv/companion/venv/bin/python manage.py migrate --plan
/srv/companion/venv/bin/python manage.py migrate --noinput
/srv/companion/venv/bin/python manage.py migrate --check
/srv/companion/venv/bin/python manage.py showmigrations badges | grep -q '\[X\] 0001_initial'
/srv/companion/venv/bin/python manage.py showmigrations badges | grep -q '\[X\] 0002_import_attendance_awards'

after_counts="$(/srv/companion/venv/bin/python manage.py shell -c \
  "from django.contrib.auth import get_user_model; from classes.models import LearningClass,Enrollment; from courses.models import Course,KnowledgePoint; from attendance.models import AttendanceRecord,AttendanceBadgeAward; from prestudy.models import PreviewRecord; from practice.models import Attempt; from challenge.models import ChallengeAttempt; print(':'.join(map(str,[get_user_model().objects.count(),LearningClass.objects.count(),Enrollment.objects.count(),Course.objects.count(),KnowledgePoint.objects.count(),AttendanceRecord.objects.count(),AttendanceBadgeAward.objects.count(),PreviewRecord.objects.count(),Attempt.objects.count(),ChallengeAttempt.objects.count()])))" \
  | tail -n 1)"
echo "Business counts after migration: $after_counts"
if [[ "$before_counts" != "$after_counts" ]]; then
  echo "Existing business counts changed during migration" >&2
  exit 1
fi

badge_counts="$(/srv/companion/venv/bin/python manage.py shell -c \
  "from badges.models import BadgeAward; print(f'{BadgeAward.objects.count()}:{BadgeAward.objects.filter(code=\"attendance_achiever\").count()}')" \
  | tail -n 1)"
echo "Unified badge counts: $badge_counts"

grep -R -q 'learning-companion-star' frontend/dist/assets
grep -R -q '班级奖章' frontend/dist/assets
nginx -t

systemctl start companion
systemctl is-active --quiet companion
for attempt in {1..20}; do
  if curl --fail --silent http://127.0.0.1:8000/api/v1/health/ >/dev/null; then
    break
  fi
  if (( attempt == 20 )); then
    echo "Application did not become healthy after restart" >&2
    exit 1
  fi
  sleep 1
done

curl --fail --silent http://127.0.0.1:8000/badges/ | grep -q 'id="app"'
curl --fail --silent http://127.0.0.1/api/v1/health/ >/dev/null
for endpoint in badges/definitions badges/me badges/class-overview; do
  status="$(curl --silent --output /dev/null --write-out '%{http_code}' \
    "http://127.0.0.1:8000/api/v1/$endpoint/")"
  if [[ "$status" != "401" && "$status" != "403" ]]; then
    echo "Unexpected unauthenticated $endpoint response: $status" >&2
    exit 1
  fi
done

trap - EXIT
echo "Release complete: $release_name"
echo "Application backup: $app_backup"
echo "Database backup: $database_backup"

