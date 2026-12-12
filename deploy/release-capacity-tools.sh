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
  core/management/commands/seed_capacity_data.py \
  scripts/capacity_test.py deploy/capacity-monitor.sh docs/2核2G部署.md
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

tar -xzf "$release_archive" -C "$app_root"
chown companion:companion \
  "$app_root/core/management/commands/seed_capacity_data.py" \
  "$app_root/scripts/capacity_test.py" \
  "$app_root/deploy/capacity-monitor.sh" \
  "$app_root/docs/2核2G部署.md" \
  "$app_root/docs/容量验收报告-20261025.md" \
  "$app_root/deploy/release-capacity-tools.sh"
cd "$app_root"
/srv/companion/venv/bin/python manage.py check
echo "Capacity tools release complete: $release_name"
echo "Application backup: $backup_root/code.tar.gz"
echo "Database backup: $backup_root/database.sql.gz"
