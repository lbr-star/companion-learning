#!/usr/bin/env bash
set -euo pipefail
archive="${1:?archive required}"
app=/srv/companion/current
backup=/srv/companion/releases/challenge-retry-20261115-1
test -f "$archive"
test ! -e "$backup"
mkdir -m 700 "$backup"
tar -C "$app" -czf "$backup/code.tar.gz" challenge analytics/selectors.py frontend/dist miniapp/pages/challenge
tar -tzf "$backup/code.tar.gz" >/dev/null
set -a
source /etc/companion/companion.env
set +a
MYSQL_PWD="$DJANGO_DB_PASSWORD" mysqldump --host="${DJANGO_DB_HOST:-127.0.0.1}" --port="${DJANGO_DB_PORT:-3306}" --user="$DJANGO_DB_USER" --single-transaction --quick --no-tablespaces "$DJANGO_DB_NAME" | gzip > "$backup/database.sql.gz"
gzip -t "$backup/database.sql.gz"
cd "$app"
changed=0
rollback() {
  code=$?
  if (( code != 0 && changed == 1 )); then
    tar -xzf "$backup/code.tar.gz" -C "$app"
    chown -R companion:companion challenge analytics/selectors.py frontend/dist miniapp/pages/challenge
    systemctl restart companion
  fi
  exit "$code"
}
trap rollback EXIT
systemctl stop companion
changed=1
before=$(/srv/companion/venv/bin/python manage.py shell -c "from challenge.models import ChallengeAttempt; from badges.models import BadgeAward; print(ChallengeAttempt.objects.count(),BadgeAward.objects.count())" | tail -1)
# Overlay assets: keep old hashed chunks for already-open browser tabs.
tar -xzf "$archive" -C "$app"
chown -R companion:companion challenge analytics/selectors.py frontend/dist miniapp/pages/challenge
find frontend/dist -type d -exec chmod 755 {} +
find frontend/dist -type f -exec chmod 644 {} +
/srv/companion/venv/bin/python manage.py check
/srv/companion/venv/bin/python manage.py migrate --check
after=$(/srv/companion/venv/bin/python manage.py shell -c "from challenge.models import ChallengeAttempt; from badges.models import BadgeAward; print(ChallengeAttempt.objects.count(),BadgeAward.objects.count())" | tail -1)
test "$before" = "$after"
/srv/companion/venv/bin/python manage.py shell -c "from django.contrib.auth import get_user_model; from challenge.views import campaign_queryset; u=get_user_model().objects.filter(account_profile__role='student').first(); print('MYSQL_REWARDS_QUERY_OK',len(list(campaign_queryset(u)[:5])) if u else 0)"
systemctl start companion
for attempt in {1..15}; do
  if curl --max-time 5 --fail --silent http://127.0.0.1:8000/api/v1/health/ >/dev/null; then break; fi
  sleep 1
done
curl --max-time 10 --fail --silent http://127.0.0.1:8000/api/v1/health/ >/dev/null
systemctl is-active --quiet companion
echo "RELEASE_OK records_before=$before records_after=$after backup=$backup"
trap - EXIT
