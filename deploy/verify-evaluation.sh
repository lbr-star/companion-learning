#!/usr/bin/env bash
set -euo pipefail

set -a
# shellcheck disable=SC1091
source /etc/companion/companion.env
set +a

cd /srv/companion/current
/srv/companion/venv/bin/python manage.py check
/srv/companion/venv/bin/python manage.py showmigrations evaluation
/srv/companion/venv/bin/python manage.py shell -c "from django.db import connection; from evaluation.models import EvaluationCycle, EvaluationSubmission, EvaluationResult, EvaluationReviewRequest; expected={'evaluation_evaluationcycle','evaluation_evaluationcycledimension','evaluation_evaluationsubmission','evaluation_evaluationscore','evaluation_evaluationresult','evaluation_evaluationresultversion','evaluation_evaluationreviewrequest','evaluation_evaluationexportlog'}; missing=expected-set(connection.introspection.table_names()); assert not missing, f'Missing evaluation tables: {sorted(missing)}'; result_columns={item.name for item in connection.introspection.get_table_description(connection.cursor(),'evaluation_evaluationresult')}; review_columns={item.name for item in connection.introspection.get_table_description(connection.cursor(),'evaluation_evaluationreviewrequest')}; assert {'is_complete','is_forced_publish','publish_reason'} <= result_columns; assert 'result_version' in review_columns; print('EVALUATION_COUNTS', {'cycles': EvaluationCycle.objects.count(), 'submissions': EvaluationSubmission.objects.count(), 'results': EvaluationResult.objects.count(), 'reviews': EvaluationReviewRequest.objects.count()})"
curl --fail --silent --show-error http://127.0.0.1:8000/api/v1/health/ >/dev/null
curl --fail --silent --show-error http://127.0.0.1:8000/evaluation/ >/dev/null
echo "Evaluation verification complete"
