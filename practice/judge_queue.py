"""Bounded FIFO on the existing single-host database and shared lock directory."""
import logging
import threading
from contextlib import ExitStack
from datetime import timedelta
from uuid import UUID

from django.conf import settings
from django.db import connections, transaction
from django.utils import timezone
from rest_framework.views import APIView

from accounts.services import can_access, role_for
from core.api import error, success
from core.resource_locks import ResourceBusy, single_process_group_slot
from .code_executor import CodeExecutorBusy, SandboxUnavailable, check_judge_capacity
from .models import Attempt, JudgeJob, Practice
from .selectors import visible_practices
from .serializers import AttemptSerializer
from .services import grade_attempt

logger = logging.getLogger(__name__)
ACTIVE = ('queued', 'running')


def _active():
    return JudgeJob.objects.filter(state__in=ACTIVE)


def _receipt(request, job):
    data = {'token': str(job.token), 'state': job.state}
    if job.state == 'done':
        if job.level_id:
            from challenge.models import ChallengeAttempt
            from challenge.serializers import ChallengeAttemptSerializer
            attempts = ChallengeAttempt.objects.filter(publication_id=job.target_id, level_id=job.level_id)
            serializer = ChallengeAttemptSerializer
        else:
            attempts = Attempt.objects.filter(practice_id=job.target_id)
            serializer = AttemptSerializer
        attempt = attempts.filter(pk=job.attempt_id, student=request.user).select_related(
            'student', 'student__account_profile',
        ).first()
        if not attempt:
            return error(request, 'not_found', '作答记录不存在', status=404)
        data['attempt'] = serializer(attempt).data
    elif job.state == 'failed':
        data['error'] = job.error
    else:
        if job.state == 'queued':
            data['position'] = 1 + _active().filter(pk__lt=job.pk).count()
        transaction.on_commit(wake_worker)
    return success(request, data, status=202 if job.state in ACTIVE else 200)


class JudgeStatusView(APIView):
    allowed_roles = {'student'}

    def get(self, request, token):
        job = JudgeJob.objects.defer('answers', 'revision').filter(token=token, student=request.user).first()
        if not job:
            return error(request, 'not_found', '未找到提交，请检查作答记录', status=404)
        return _receipt(request, job)


def enqueue(request, target, questions, answers, level_id=None):
    try:
        token = UUID(str(request.data['judge_token']))
    except (ValueError, TypeError):
        return error(request, 'invalid_request', '提交编号无效')
    rows = list(questions.order_by('order', 'id').values_list('id', 'updated_at', 'question_type'))
    if not any(kind == 'programming' for _, _, kind in rows):
        return error(request, 'invalid_request', '当前题目已变更，请重新打开')
    if set(answers) - {str(pk) for pk, _, _ in rows}:
        return error(request, 'invalid_request', '作答中包含无效题目')
    for pk, _, kind in rows:
        value = answers.get(str(pk), '')
        if kind == 'programming' and (not isinstance(value, str) or len(value) > settings.CODE_EXECUTOR_MAX_SOURCE_CHARS):
            return error(request, 'invalid_request', '请检查程序格式和长度')
    try:
        # Admission is serialized only for a short DB operation, never during Docker execution.
        with single_process_group_slot('judge-admit', timeout=1), transaction.atomic():
            job = JudgeJob.objects.filter(token=token).first()
            if job:
                if (job.student_id, job.target_id, job.level_id) != (request.user.pk, target.pk, level_id):
                    return error(request, 'invalid_request', '提交编号无效')
            elif _active().filter(student=request.user).exists():
                transaction.on_commit(wake_worker)
                return error(request, 'judge_pending', '已有提交正在判分，请等待完成后再提交', status=409)
            elif _active().count() >= settings.JUDGE_QUEUE_CAPACITY:
                transaction.on_commit(wake_worker)
                return error(request, 'judge_queue_full', '判题队列已满，本次未提交，请稍后重试', status=429)
            else:
                check_judge_capacity()
                job = JudgeJob.objects.create(
                    token=token, student=request.user, target_id=target.pk, level_id=level_id,
                    answers=answers, revision=[[pk, updated.isoformat()] for pk, updated, _ in rows],
                )
    except CodeExecutorBusy as exc:
        return error(request, 'code_executor_busy', str(exc), status=429)
    except SandboxUnavailable as exc:
        return error(request, 'code_sandbox_unavailable', str(exc), status=503)
    except ResourceBusy:
        return error(request, 'judge_queue_busy', '提交人数较多，请稍后重试', status=429)
    except OSError:
        return error(request, 'code_sandbox_unavailable', '判题服务暂时不可用', status=503)
    return _receipt(request, job)


def _grade(job):
    user = job.student
    if not can_access(user) or role_for(user) != 'student':
        raise ValueError('学生账号已停用或身份已变更')
    if job.level_id:
        from challenge.selectors import visible_campaigns
        from challenge.services import submit_challenge
        campaign = visible_campaigns(user).filter(pk=job.target_id).first()
        level = campaign.playable_levels.filter(pk=job.level_id).first() if campaign else None
        if not level:
            raise ValueError('关卡已删除或无权访问')
        submit_challenge(campaign=campaign, level=level, student=user, answers=job.answers, job=job)
    else:
        practice = visible_practices(user).filter(pk=job.target_id, status=Practice.Status.PUBLISHED).first()
        if not practice:
            raise ValueError('练习已关闭或无权访问')
        grade_attempt(practice=practice, student=user, answers=job.answers, job=job)


def drain():
    # With the exclusive worker lock, 'running' means recovery after a process exit.
    expired = JudgeJob.objects.filter(created_at__lt=timezone.now() - timedelta(days=1)).exclude(
        state__in=ACTIVE,
    ).values_list('pk', flat=True)[:200]
    JudgeJob.objects.filter(pk__in=list(expired)).delete()
    while job := _active().select_related('student').order_by('pk').first():
        JudgeJob.objects.filter(pk=job.pk).update(state='running')
        try:
            if timezone.now() - job.created_at > timedelta(minutes=30):
                raise ValueError('排队超时，未计入作答次数，请重新提交')
            _grade(job)
            continue
        except (ValueError, SandboxUnavailable, CodeExecutorBusy) as exc:
            message = str(exc)
        except Exception:
            logger.exception('Judge job %s failed', job.pk)
            message = '判题异常，请检查作答记录后重试'
        JudgeJob.objects.filter(pk=job.pk, state='running').update(state='failed', answers={}, error=message[:300])


def _worker(lock):
    try:
        with lock:
            drain()
        # An enqueue can see the lock just after drain's final empty SELECT.
        # Check once more after releasing it to avoid stranding that submission.
        if _active().exists():
            wake_worker()
    except Exception:
        logger.exception('Judge queue interrupted')
    finally:
        connections.close_all()


def wake_worker():
    # At most one transient thread across all Gunicorn workers. A later poll can
    # resume pending work after a restart. No DB connection is shared with the request.
    lock = ExitStack()
    try:
        lock.enter_context(single_process_group_slot('judge-worker', timeout=0))
        threading.Thread(target=_worker, args=(lock,), daemon=True, name='judge-fifo').start()
    except ResourceBusy:
        return
    except Exception:
        lock.close()
        logger.exception('Cannot start judge worker')
