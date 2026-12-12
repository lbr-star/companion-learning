#!/usr/bin/env bash
set -euo pipefail

release_archive="${1:?release archive path is required}"
release_name="${2:?release name is required}"
app_root="/srv/companion/current"
backup_root="/srv/companion/releases/$release_name"
environment_file="/etc/companion/companion.env"

tar -tzf "$release_archive" >/dev/null
mkdir -p "$backup_root"
umask 077
tar -C "$app_root" -czf "$backup_root/code.tar.gz" \
  ai/providers.py ai/services.py ai/tests.py
tar -tzf "$backup_root/code.tar.gz" >/dev/null

set -a
# shellcheck disable=SC1090
source "$environment_file"
set +a
MYSQL_PWD="$DJANGO_DB_PASSWORD" mysqldump \
  --host="${DJANGO_DB_HOST:-127.0.0.1}" \
  --port="${DJANGO_DB_PORT:-3306}" \
  --user="$DJANGO_DB_USER" \
  --single-transaction --quick --routines --triggers --no-tablespaces \
  "$DJANGO_DB_NAME" | gzip -c > "$backup_root/database.sql.gz"
gzip -t "$backup_root/database.sql.gz"

trap 'systemctl start companion >/dev/null 2>&1 || true' EXIT
systemctl stop companion
tar -xzf "$release_archive" -C "$app_root"
chown companion:companion \
  "$app_root/ai/providers.py" "$app_root/ai/services.py" "$app_root/ai/tests.py" \
  "$app_root/deploy/release-ai-resilience.sh"

cd "$app_root"
/srv/companion/venv/bin/python manage.py check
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
trap - EXIT

echo "AI resilience release complete: $release_name"
echo "Application backup: $backup_root/code.tar.gz"
echo "Database backup: $backup_root/database.sql.gz"
