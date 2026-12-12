#!/usr/bin/env bash
set -euo pipefail
archive="${1:?archive required}"
app=/srv/companion/current
backup=/srv/companion/releases/challenge-removal-20261118-3
python=/srv/companion/venv/bin/python
code=(challenge/views.py challenge/services.py config/urls.py)
tar -tzf "$archive" >/dev/null
mkdir -m 700 "$backup"
tar -C "$app" -czf "$backup/code.tar.gz" "${code[@]}" frontend/dist/index.html
tar -tzf "$backup/code.tar.gz" >/dev/null

set -a
source /etc/companion/companion.env
set +a
MYSQL_PWD="$DJANGO_DB_PASSWORD" mysqldump --host="${DJANGO_DB_HOST:-127.0.0.1}" --port="${DJANGO_DB_PORT:-3306}" --user="$DJANGO_DB_USER" --single-transaction --quick --no-tablespaces "$DJANGO_DB_NAME" | gzip > "$backup/database.sql.gz"
gzip -t "$backup/database.sql.gz"

cd "$app"
grep -Fq '    ChallengeCampaignListView,' config/urls.py
grep -Fq "name='api-challenge-detail'" config/urls.py
if grep -Fq 'ChallengeCampaignRemoveView' config/urls.py; then
  echo 'Removal route already present' >&2
  exit 1
fi
sed -e '/^[[:space:]]*ChallengeCampaignListView,/a\    ChallengeCampaignRemoveView,' \
  -e "/name='api-challenge-detail'/a\    path('api/v1/challenges/<int:campaign_id>/remove/', ChallengeCampaignRemoveView.as_view(), name='api-challenge-remove')," \
  config/urls.py > "$backup/urls.new.py"
grep -Fq '    ChallengeCampaignRemoveView,' "$backup/urls.new.py"
counts() {
  "$python" manage.py shell -c 'from challenge.models import ChallengeCampaign, ChallengeLevel, ChallengeQuestion, ChallengeAttempt, ChallengeBadgeAward; print(*(m.objects.count() for m in (ChallengeCampaign, ChallengeLevel, ChallengeQuestion, ChallengeAttempt, ChallengeBadgeAward)))' | tail -1
}
rollback() {
  status=$?
  if (( status != 0 )); then
    tar -xzf "$backup/code.tar.gz" -C "$app"
    chown companion:companion "${code[@]}" frontend/dist/index.html
    systemctl restart companion
  fi
  exit "$status"
}
trap rollback EXIT
systemctl stop companion
before=$(counts)
tar -xzf "$archive" --no-overwrite-dir -C "$app" challenge/views.py challenge/services.py frontend/dist/assets
install -m 644 "$backup/urls.new.py" config/urls.py
find frontend/dist/assets -type f -exec chmod 644 {} +
tar -xzf "$archive" --no-overwrite-dir -C "$app" frontend/dist/index.html
chown companion:companion "${code[@]}" frontend/dist/index.html
chmod 644 frontend/dist/index.html
"$python" manage.py check
"$python" manage.py migrate --check
after=$(counts)
test "$before" = "$after"
systemctl start companion
for attempt in {1..15}; do
  if curl --max-time 4 -fsS http://127.0.0.1:8000/api/v1/health/ >/dev/null; then break; fi
  sleep 1
done
entry=$(grep -oE 'assets/index-[A-Za-z0-9_-]+\.js' frontend/dist/index.html)
curl --max-time 8 -fsS http://127.0.0.1:8000/challenge/ | grep -F "$entry"
status=$(curl --max-time 8 -sS -X DELETE -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/api/v1/challenges/0/remove/)
[[ "$status" = 401 || "$status" = 403 ]]
systemctl is-active --quiet companion
trap - EXIT
echo "RELEASE_OK counts_before=$before counts_after=$after anonymous_delete=$status backup=$backup"
