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

tar -tzf "$release_archive" >/dev/null
mkdir -p "$backup_root"
umask 077
tar -C "$app_root" -czf "$app_backup" practice challenge frontend miniapp deploy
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
  "from practice.models import Practice,Attempt; from challenge.models import ChallengeLevel,ChallengeAttempt; print(f'{Practice.objects.count()}:{Attempt.objects.count()}:{ChallengeLevel.objects.count()}:{ChallengeAttempt.objects.count()}')" \
  | tail -n 1)"
echo "Learning record counts before migration: $before_counts"

deployed=0
rollback() {
  status=$?
  if (( status != 0 && deployed == 1 )); then
    echo "Release failed; restoring previous code package" >&2
    systemctl stop companion >/dev/null 2>&1 || true
    rm -rf -- \
      "$app_root/practice" "$app_root/challenge" "$app_root/frontend" \
      "$app_root/miniapp" "$app_root/deploy"
    tar -xzf "$app_backup" -C "$app_root" || true
    chown -R companion:companion \
      "$app_root/practice" "$app_root/challenge" "$app_root/frontend" \
      "$app_root/miniapp" "$app_root/deploy" || true
    systemctl start companion >/dev/null 2>&1 || true
  fi
  exit "$status"
}
trap rollback EXIT

systemctl stop companion
deployed=1
tar -xzf "$release_archive" -C "$app_root"
chown -R companion:companion \
  "$app_root/practice" "$app_root/challenge" "$app_root/frontend" \
  "$app_root/miniapp" "$app_root/deploy"

cd "$app_root"
/srv/companion/venv/bin/python manage.py check
/srv/companion/venv/bin/python manage.py migrate --plan
/srv/companion/venv/bin/python manage.py migrate --noinput
/srv/companion/venv/bin/python manage.py migrate --check
/srv/companion/venv/bin/python manage.py showmigrations practice challenge \
  | grep -q '\[X\] 0004_unlimited_attempts'
/srv/companion/venv/bin/python manage.py showmigrations practice challenge \
  | grep -q '\[X\] 0003_unlimited_attempts'

after_counts="$(/srv/companion/venv/bin/python manage.py shell -c \
  "from practice.models import Practice,Attempt; from challenge.models import ChallengeLevel,ChallengeAttempt; assert Practice().max_attempts == 0; assert ChallengeLevel().max_attempts == 0; print(f'{Practice.objects.count()}:{Attempt.objects.count()}:{ChallengeLevel.objects.count()}:{ChallengeAttempt.objects.count()}')" \
  | tail -n 1)"
echo "Learning record counts after migration: $after_counts"
if [[ "$before_counts" != "$after_counts" ]]; then
  echo "Existing learning record counts changed during migration" >&2
  exit 1
fi

grep -R -q '不限次数' frontend/dist/assets
grep -q '不限次数' miniapp/pages/practice/index.wxml
grep -q '不限次数' miniapp/pages/challenge/index.wxml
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

curl --fail --silent http://127.0.0.1:8000/practice/ | grep -q 'id="app"'
curl --fail --silent http://127.0.0.1:8000/challenge/ | grep -q 'id="app"'
for endpoint in practices challenges; do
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
