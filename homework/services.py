from django.db import transaction
from django.utils import timezone

from files.services import delete_private_file_safely, save_private_file
from .models import Submission


def submit_assignment(*, assignment, student, content, uploaded_file=None):
    current_submission = Submission.objects.filter(
        assignment=assignment, student=student,
    ).first()
    if current_submission and current_submission.status == Submission.Status.GRADED:
        raise ValueError('作业已批改，不能再次提交')
    if not content.strip() and uploaded_file is None and not (
        current_submission and current_submission.attachment_id
    ):
        raise ValueError('请填写提交内容或上传附件')

    new_attachment = (
        save_private_file(owner=student, uploaded_file=uploaded_file)
        if uploaded_file is not None else None
    )
    try:
        with transaction.atomic():
            submission = Submission.objects.select_for_update().filter(
                assignment=assignment, student=student,
            ).first()
            if submission and submission.status == Submission.Status.GRADED:
                raise ValueError('作业已批改，不能再次提交')
            old_attachment = submission.attachment if submission else None
            attachment = new_attachment or old_attachment
            if submission is None:
                submission = Submission.objects.create(
                    assignment=assignment,
                    student=student,
                    content=content.strip(),
                    attachment=attachment,
                )
            else:
                submission.content = content.strip()
                submission.attachment = attachment
                submission.status = Submission.Status.SUBMITTED
                submission.save(update_fields=('content', 'attachment', 'status', 'updated_at'))
            if new_attachment and old_attachment and old_attachment.pk != new_attachment.pk:
                transaction.on_commit(lambda: delete_private_file_safely(old_attachment))
            return submission
    except Exception:
        if new_attachment:
            delete_private_file_safely(new_attachment)
        raise


@transaction.atomic
def grade_submission(*, submission, grader, score, feedback):
    submission.score = score
    submission.feedback = feedback.strip()
    submission.status = Submission.Status.GRADED
    submission.graded_by = grader
    submission.graded_at = timezone.now()
    submission.save(update_fields=(
        'score', 'feedback', 'status', 'graded_by', 'graded_at', 'updated_at',
    ))
    return submission


@transaction.atomic
def batch_grade_submissions(*, assignment, grader, grades):
    student_ids = [item['student_id'] for item in grades]
    submissions = {
        item.student_id: item
        for item in Submission.objects.select_for_update().filter(
            assignment=assignment, student_id__in=student_ids,
        )
    }
    missing = [student_id for student_id in student_ids if student_id not in submissions]
    if missing:
        raise ValueError(f'学生 {missing[0]} 尚未提交作业')
    graded_at = timezone.now()
    updated = []
    for grade in grades:
        submission = submissions[grade['student_id']]
        submission.score = grade['score']
        submission.feedback = grade['feedback'].strip()
        submission.status = Submission.Status.GRADED
        submission.graded_by = grader
        submission.graded_at = graded_at
        submission.updated_at = graded_at
        updated.append(submission)
    Submission.objects.bulk_update(
        updated,
        ('score', 'feedback', 'status', 'graded_by', 'graded_at', 'updated_at'),
    )
    return updated
