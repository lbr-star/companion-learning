#!/usr/bin/env bash
set -euo pipefail

set -a
# shellcheck disable=SC1091
source /etc/companion/companion.env
set +a

cd /srv/companion/current
/srv/companion/venv/bin/python manage.py check
/srv/companion/venv/bin/python manage.py showmigrations courses prestudy challenge
/srv/companion/venv/bin/python manage.py shell -c "from django.db import connection; from prestudy.models import PreviewTask; from challenge.models import ChallengeCampaign; columns={item.name for item in connection.introspection.get_table_description(connection.cursor(),'challenge_challengecampaign')}; assert 'knowledge_point_id' in columns; print('UNLINKED_PRESTUDY', PreviewTask.objects.filter(knowledge_point__isnull=True).count()); print('UNLINKED_CHALLENGES', ChallengeCampaign.objects.filter(knowledge_point__isnull=True).count())"

grep -l '匹配课程三级目录' frontend/dist/assets/CourseCatalogSelector-*.js >/dev/null
grep -l 'CourseCatalogSelector' frontend/dist/assets/PrestudyView-*.js >/dev/null
grep -l 'CourseCatalogSelector' frontend/dist/assets/ChallengeView-*.js >/dev/null
grep -l '折叠全部' frontend/dist/assets/CourseManageView-*.js >/dev/null

curl --fail --silent --show-error http://127.0.0.1:8000/api/v1/health/ >/dev/null
curl --fail --silent --show-error http://127.0.0.1:8000/api/v1/ready/ >/dev/null
systemctl is-active --quiet companion
systemctl show companion -p NRestarts -p MemoryCurrent --no-pager
echo 'Catalog linking verification complete'
