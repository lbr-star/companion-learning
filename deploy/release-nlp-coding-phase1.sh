#!/usr/bin/env bash
set -euo pipefail

release_archive="${1:?release archive path is required}"
release_name="${2:?release name is required}"
app_root="/srv/companion/current"
backup_root="/srv/companion/releases/$release_name"
environment_file="/etc/companion/companion.env"
app_backup="$backup_root/code.tar.gz"
env_backup="$backup_root/companion.env.bak"
database_backup="$backup_root/database.sql.gz"
enable_nlp_image="${ENABLE_NLP_JUDGE_IMAGE:-1}"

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
  practice/models.py practice/serializers.py practice/views.py \
  practice/code_executor.py practice/tests.py practice/migrations \
  challenge/models.py challenge/serializers.py challenge/tests.py challenge/migrations \
  config/settings.py config/urls.py \
  frontend/dist
tar -tzf "$app_backup" >/dev/null
cp -p "$environment_file" "$env_backup"
chmod 600 "$env_backup"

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
counts() {
  /srv/companion/venv/bin/python manage.py shell -c \
    "from django.contrib.auth import get_user_model; from classes.models import LearningClass; from courses.models import Course; from practice.models import Practice, Question, Attempt; from challenge.models import ChallengeCampaign, ChallengeQuestion, ChallengeAttempt; print(':'.join(map(str, [get_user_model().objects.count(), LearningClass.objects.count(), Course.objects.count(), Practice.objects.count(), Question.objects.count(), Attempt.objects.count(), ChallengeCampaign.objects.count(), ChallengeQuestion.objects.count(), ChallengeAttempt.objects.count()])))" \
    | tail -n 1
}

before_counts="$(counts)"
echo "Business counts before migration: $before_counts"

upsert_env() {
  local key="$1"
  local value="$2"
  if grep -qE "^${key}=" "$environment_file"; then
    sed -i "s|^${key}=.*|${key}=${value}|" "$environment_file"
  else
    printf '\n%s=%s\n' "$key" "$value" >> "$environment_file"
  fi
}

deployed=0
rollback() {
  status=$?
  if (( status != 0 && deployed == 1 )); then
    echo "Release failed; restoring previous code and environment" >&2
    systemctl stop companion >/dev/null 2>&1 || true
    rm -rf -- "$app_root/frontend/dist"
    tar -xzf "$app_backup" -C "$app_root" || true
    cp -p "$env_backup" "$environment_file" || true
    chmod 600 "$environment_file" || true
    chown -R companion:companion \
      "$app_root/practice" "$app_root/challenge" "$app_root/config" "$app_root/frontend/dist" || true
    systemctl start companion >/dev/null 2>&1 || true
  fi
  exit "$status"
}
trap rollback EXIT

systemctl stop companion
deployed=1
rm -rf -- "$app_root/frontend/dist"
tar -xzf "$release_archive" -C "$app_root"
chown -R companion:companion \
  "$app_root/practice" "$app_root/challenge" "$app_root/config" \
  "$app_root/frontend/dist" "$app_root/deploy/nlp-judge.Dockerfile" \
  "$app_root/deploy/release-nlp-coding-phase1.sh"
find "$app_root/frontend/dist" -type d -exec chmod 755 {} +
find "$app_root/frontend/dist" -type f -exec chmod 644 {} +

if [[ "$enable_nlp_image" == "1" ]]; then
  upsert_env "CODE_EXECUTOR_IMAGE" "companion-nlp-judge:py312"
  upsert_env "CODE_EXECUTOR_MEMORY" "512m"
  upsert_env "CODE_EXECUTOR_PIDS_LIMIT" "64"
  upsert_env "CODE_EXECUTOR_TMPFS_SIZE" "32m"
  upsert_env "CODE_EXECUTOR_TOTAL_TIMEOUT" "20"
  upsert_env "CODE_EXECUTOR_QUEUE_WAIT" "5"
  chmod 600 "$environment_file"
fi

set -a
# shellcheck disable=SC1090
source "$environment_file"
set +a

cd "$app_root"
/srv/companion/venv/bin/python manage.py check
/srv/companion/venv/bin/python manage.py migrate --plan
/srv/companion/venv/bin/python manage.py migrate --noinput
/srv/companion/venv/bin/python manage.py migrate --check
/srv/companion/venv/bin/python manage.py showmigrations practice | grep -q '\[X\] 0005_question_starter_code'
/srv/companion/venv/bin/python manage.py showmigrations challenge | grep -q '\[X\] 0008_challengequestion_starter_code'

after_counts="$(counts)"
echo "Business counts after migration: $after_counts"
if [[ "$before_counts" != "$after_counts" ]]; then
  echo "Existing business counts changed during migration" >&2
  exit 1
fi

ls "$app_root/frontend/dist/assets"/PythonCodeEditor-*.js >/dev/null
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

entry="$(grep -oE 'assets/index-[A-Za-z0-9_-]+\.js' "$app_root/frontend/dist/index.html")"
curl --fail --silent http://127.0.0.1:8000/practice/ | grep -F "$entry" >/dev/null
curl --fail --silent http://127.0.0.1:8000/challenge/ | grep -F "$entry" >/dev/null
curl --fail --silent http://127.0.0.1/api/v1/health/ >/dev/null
run_status="$(curl --silent --output /dev/null --write-out '%{http_code}' -X POST http://127.0.0.1:8000/api/v1/practices/0/questions/0/run/)"
if [[ "$run_status" != "401" && "$run_status" != "403" ]]; then
  echo "Unexpected unauthenticated practice run response: $run_status" >&2
  exit 1
fi

trap - EXIT
echo "RELEASE_OK release=$release_name counts=$after_counts run_status=$run_status backup=$backup_root"
