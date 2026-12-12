#!/usr/bin/env bash
set -euo pipefail

app_dir=/srv/companion/current
archive=/tmp/ai-free47-fallback-20261026-2.tar.gz
backup_dir=/srv/companion/releases/ai-free47-fallback-20261026-2-backup
env_file=/etc/companion/companion.env

install -d -m 700 "$backup_dir/ai" "$backup_dir/config"
cp -a "$app_dir/ai/providers.py" "$backup_dir/ai/providers.py"
cp -a "$app_dir/ai/services.py" "$backup_dir/ai/services.py"
cp -a "$app_dir/config/settings.py" "$backup_dir/config/settings.py"
cp -a "$app_dir/.zhipu-model" "$backup_dir/.zhipu-model"
cp -a "$env_file" "$backup_dir/companion.env"

python3 - "$app_dir/db.sqlite3" "$backup_dir/db.sqlite3" <<'PY'
import sqlite3
import sys

source = sqlite3.connect(sys.argv[1])
target = sqlite3.connect(sys.argv[2])
try:
    source.backup(target)
finally:
    target.close()
    source.close()
PY

tar -xzf "$archive" -C "$app_dir"
chown companion:companion \
    "$app_dir/ai/providers.py" \
    "$app_dir/ai/services.py" \
    "$app_dir/config/settings.py" \
    "$app_dir/.zhipu-model"
chmod 640 "$app_dir/ai/providers.py" "$app_dir/ai/services.py" "$app_dir/config/settings.py"
chmod 600 "$app_dir/.zhipu-model"

python3 - "$env_file" <<'PY'
from pathlib import Path
import sys

path = Path(sys.argv[1])
updates = {
    'ZHIPU_MODEL': 'glm-4.7-flash',
    'ZHIPU_FALLBACK_MODEL': 'glm-4-flash',
    'ZHIPU_THINKING_MODE': 'disabled',
    'ZHIPU_PRIMARY_TIMEOUT': '12',
}
lines = path.read_text(encoding='utf-8').splitlines()
seen = set()
output = []
for line in lines:
    key = line.split('=', 1)[0] if '=' in line else ''
    if key in updates:
        output.append(f'{key}={updates[key]}')
        seen.add(key)
    else:
        output.append(line)
for key, value in updates.items():
    if key not in seen:
        output.append(f'{key}={value}')
path.write_text('\n'.join(output) + '\n', encoding='utf-8')
PY

systemctl restart companion
systemctl is-active --quiet companion

cd "$app_dir"
sudo -u companion /srv/companion/venv/bin/python manage.py check

for attempt in 1 2 3 4 5; do
    if curl -fsS --max-time 5 http://127.0.0.1:8000/login/ >/dev/null; then
        break
    fi
    if [[ "$attempt" == 5 ]]; then
        exit 1
    fi
    sleep 1
done

grep -E '^(AI_PROVIDER|ZHIPU_MODEL|ZHIPU_FALLBACK_MODEL|ZHIPU_THINKING_MODE|ZHIPU_TIMEOUT|ZHIPU_PRIMARY_TIMEOUT|ZHIPU_MAX_TOKENS)=' "$env_file"
echo 'deployment_status=success'
