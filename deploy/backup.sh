#!/usr/bin/env bash
set -euo pipefail

umask 077
: "${DB_NAME:?DB_NAME is required}"
: "${DB_USER:?DB_USER is required}"
: "${DB_PASSWORD:?DB_PASSWORD is required}"

DB_HOST="${DB_HOST:-127.0.0.1}"
BACKUP_ROOT="${BACKUP_ROOT:-/srv/companion/backups}"
APP_ROOT="${APP_ROOT:-/srv/companion/current}"
RETENTION_DAYS="${RETENTION_DAYS:-7}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"

mkdir -p "$BACKUP_ROOT"
database_temp="$BACKUP_ROOT/database-$STAMP.sql.gz.tmp"
database_final="$BACKUP_ROOT/database-$STAMP.sql.gz"
media_temp="$BACKUP_ROOT/media-$STAMP.tar.gz.tmp"
media_final="$BACKUP_ROOT/media-$STAMP.tar.gz"

MYSQL_PWD="$DB_PASSWORD" mysqldump \
  --host="$DB_HOST" --user="$DB_USER" \
  --single-transaction --quick --routines --triggers "$DB_NAME" \
  | gzip -c > "$database_temp"
gzip -t "$database_temp"
mv "$database_temp" "$database_final"

tar -C "$APP_ROOT" -czf "$media_temp" media-private
tar -tzf "$media_temp" > /dev/null
mv "$media_temp" "$media_final"

find "$BACKUP_ROOT" -maxdepth 1 -type f \
  \( -name 'database-*.sql.gz' -o -name 'media-*.tar.gz' \) \
  -mtime "+$RETENTION_DAYS" -delete

printf 'Backup complete: %s and %s\n' "$database_final" "$media_final"
