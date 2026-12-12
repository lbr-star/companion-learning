#!/usr/bin/env bash
set -euo pipefail

set -a
# shellcheck disable=SC1091
source /etc/companion/companion.env
set +a

cd /srv/companion/current
/srv/companion/venv/bin/python manage.py check
/srv/companion/venv/bin/python manage.py migrate --check
/srv/companion/venv/bin/python manage.py shell -c "from django.db import connection; from accounts.models import AccountProfile; from classes.models import LearningClass; from courses.models import Course; from prestudy.models import PreviewTask, PreviewRecord; from practice.models import Practice, Attempt; from challenge.models import ChallengeCampaign; from homework.models import Assignment, Submission; from evaluation.models import EvaluationCycle, EvaluationSubmission, EvaluationResult; from ai.models import AIInteraction, WrongQuestionTutoring, TutoringFollowUp; tables=set(connection.introspection.table_names()); assert 'ai_tutoringfollowup' in tables; follow_columns={item.name for item in connection.introspection.get_table_description(connection.cursor(),'ai_tutoringfollowup')}; assert {'tutoring_id','student_id','question','answer','status','citations'} <= follow_columns; print('FULL_DATA_COUNTS', {'profiles':AccountProfile.objects.count(),'classes':LearningClass.objects.count(),'courses':Course.objects.count(),'preview_tasks':PreviewTask.objects.count(),'preview_records':PreviewRecord.objects.count(),'practices':Practice.objects.count(),'attempts':Attempt.objects.count(),'challenges':ChallengeCampaign.objects.count(),'assignments':Assignment.objects.count(),'homework_submissions':Submission.objects.count(),'evaluation_cycles':EvaluationCycle.objects.count(),'evaluation_submissions':EvaluationSubmission.objects.count(),'evaluation_results':EvaluationResult.objects.count(),'ai_interactions':AIInteraction.objects.count(),'wrong_tutoring':WrongQuestionTutoring.objects.count(),'tutoring_follow_ups':TutoringFollowUp.objects.count()})"

nginx -t
systemctl is-active --quiet companion
curl --fail --silent --show-error http://127.0.0.1:8000/api/v1/health/ >/dev/null
for route in / /login/ /prestudy/ /practice/ /challenge/ /evaluation/ /analytics/ /ai/; do
  curl --fail --silent --show-error "http://127.0.0.1:8000$route" >/dev/null
done

api_status="$(curl --silent --show-error --output /dev/null --write-out '%{http_code}' http://127.0.0.1:8000/api/v1/ai/status/)"
if [[ "$api_status" != "401" ]]; then
  echo "Unexpected unauthenticated AI status response: $api_status" >&2
  exit 1
fi

systemctl show companion -p NRestarts -p MemoryCurrent --no-pager
df -h /srv
echo "Full release verification complete"
