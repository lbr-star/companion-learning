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

tar -C "$app_root" -czf "$app_backup" \
  core/resource_locks.py core/tests.py \
  practice/code_executor.py practice/tests.py \
  frontend/src frontend/dist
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

deployed=0
rollback() {
  status=$?
  if (( status != 0 && deployed == 1 )); then
    echo "Release failed; restoring the previous code package" >&2
    systemctl stop companion >/dev/null 2>&1 || true
    tar -xzf "$app_backup" -C "$app_root" || true
    chown -R companion:companion \
      "$app_root/core" "$app_root/practice" \
      "$app_root/frontend/src" "$app_root/frontend/dist" || true
    systemctl start companion >/dev/null 2>&1 || true
  fi
  exit "$status"
}
trap rollback EXIT

systemctl stop companion
deployed=1
tar -xzf "$release_archive" -C "$app_root"
chown -R companion:companion \
  "$app_root/core" "$app_root/practice" \
  "$app_root/frontend/src" "$app_root/frontend/dist"

install -d -o companion -g companion -m 0750 /run/companion
if [[ -e /run/companion/code-executor.lock ]]; then
  chown companion:companion /run/companion/code-executor.lock
  chmod 0640 /run/companion/code-executor.lock
else
  install -o companion -g companion -m 0640 /dev/null /run/companion/code-executor.lock
fi

cd "$app_root"
/srv/companion/venv/bin/python manage.py check
grep -R -q 'Knowledge Challenge Map' frontend/dist/assets
runuser -u companion -- /srv/companion/venv/bin/python -c \
  "import fcntl; f=open('/run/companion/code-executor.lock','a+b'); fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB); fcntl.flock(f.fileno(),fcntl.LOCK_UN); f.close()"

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

test "$(stat -c '%U:%G:%a' /run/companion/code-executor.lock)" = 'companion:companion:640'
curl --fail --silent http://127.0.0.1:8000/login/ | grep -q 'id="app"'

trap - EXIT
echo "Release complete: $release_name"
echo "Application backup: $app_backup"
echo "Database backup: $database_backup"
