from django.db import migrations, models
from django.db.models import Count
import django.db.models.deletion


def backfill_attempts_and_shared_content(apps, schema_editor):
    Attempt = apps.get_model('challenge', 'ChallengeAttempt')
    Campaign = apps.get_model('challenge', 'ChallengeCampaign')
    Enrollment = apps.get_model('classes', 'Enrollment')
    db = schema_editor.connection.alias
    cursor = 0
    while True:
        attempts = list(Attempt.objects.using(db).select_related('level__campaign')
                        .filter(pk__gt=cursor).order_by('pk')[:500])
        if not attempts:
            break
        memberships = {
            (class_id, student_id): joined_at
            for class_id, student_id, joined_at in Enrollment.objects.using(db).filter(
                learning_class_id__in={item.level.campaign.learning_class_id for item in attempts},
                student_id__in={item.student_id for item in attempts},
            ).values_list('learning_class_id', 'student_id', 'joined_at')
        }
        for attempt in attempts:
            campaign = attempt.level.campaign
            attempt.publication_id = campaign.pk
            joined_at = memberships.get((campaign.learning_class_id, attempt.student_id))
            if joined_at and joined_at <= attempt.submitted_at:
                attempt.class_at_submission_id = campaign.learning_class_id
        Attempt.objects.using(db).bulk_update(attempts, ['publication', 'class_at_submission'])
        cursor = attempts[-1].pk

    def content(campaign):
        fields = ('title', 'story', 'order', 'pass_score', 'max_attempts', 'points_reward')
        questions = ('question_type', 'prompt', 'options', 'correct_answer', 'answer_config',
                     'test_cases', 'programming_language', 'explanation', 'points', 'order')
        return [
            ([getattr(level, field) for field in fields],
             [[getattr(question, field) for field in questions] for question in level.questions.all()])
            for level in campaign.levels.all()
        ]

    groups = (Campaign.objects.using(db).exclude(publication_group=None)
              .order_by().values('publication_group').annotate(total=Count('pk')).filter(total__gt=1))
    for group in groups.iterator():
        root, *others = Campaign.objects.using(db).filter(
            publication_group=group['publication_group'],
        ).prefetch_related('levels__questions').order_by('pk')
        source_content = content(root)
        for campaign in others:
            if (not campaign.attempts.exists() and not campaign.badge_awards.exists()
                    and (campaign.course_id, campaign.knowledge_point_id, campaign.two_star_score, campaign.three_star_score)
                    == (root.course_id, root.knowledge_point_id, root.two_star_score, root.three_star_score)
                    and content(campaign) == source_content):
                Campaign.objects.using(db).filter(pk=campaign.pk).update(content_source_id=root.pk)


class Migration(migrations.Migration):
    dependencies = [('challenge', '0004_challengecampaign_publication_group_and_more')]

    operations = [
        migrations.AddField(
            model_name='challengecampaign', name='content_source',
            field=models.ForeignKey(null=True, blank=True, editable=False, related_name='shared_publications',
                                    on_delete=django.db.models.deletion.PROTECT, to='challenge.challengecampaign'),
        ),
        migrations.AddField(
            model_name='challengeattempt', name='publication',
            field=models.ForeignKey(null=True, related_name='attempts', on_delete=django.db.models.deletion.PROTECT,
                                    to='challenge.challengecampaign'),
        ),
        migrations.AddField(
            model_name='challengeattempt', name='class_at_submission',
            field=models.ForeignKey(null=True, blank=True, related_name='challenge_attempts',
                                    on_delete=django.db.models.deletion.PROTECT, to='classes.learningclass'),
        ),
        migrations.RunPython(backfill_attempts_and_shared_content, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='challengeattempt', name='publication',
            field=models.ForeignKey(related_name='attempts', on_delete=django.db.models.deletion.PROTECT,
                                    to='challenge.challengecampaign'),
        ),
        migrations.AddConstraint(
            model_name='challengeattempt',
            constraint=models.UniqueConstraint(fields=('publication', 'level', 'student', 'attempt_number'),
                                               name='challenge_publication_attempt_unique'),
        ),
        migrations.RemoveConstraint(model_name='challengeattempt', name='unique_challenge_student_attempt'),
    ]
