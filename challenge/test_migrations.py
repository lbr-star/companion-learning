from uuid import uuid4

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class SharedChallengeMigrationTests(TransactionTestCase):
    previous = ('challenge', '0004_challengecampaign_publication_group_and_more')
    current = ('challenge', '0005_shared_challenge_publications')

    def test_preserves_old_records_and_marks_unknown_classes(self):
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes('challenge')
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(latest))
        executor.migrate([self.previous])
        old = executor.loader.project_state([self.previous]).apps

        users = old.get_model('auth', 'User').objects
        teacher = users.create(username='migration-teacher')
        student = users.create(username='migration-student')
        transferred = users.create(username='migration-transferred')
        courses = old.get_model('courses', 'Course').objects
        course = courses.create(code='MIG', name='迁移课程', teacher_id=teacher.pk)
        classes = old.get_model('classes', 'LearningClass').objects
        enrollments = old.get_model('classes', 'Enrollment').objects
        campaigns = old.get_model('challenge', 'ChallengeCampaign').objects
        levels = old.get_model('challenge', 'ChallengeLevel').objects
        questions = old.get_model('challenge', 'ChallengeQuestion').objects
        attempts = old.get_model('challenge', 'ChallengeAttempt').objects
        awards = old.get_model('challenge', 'ChallengeBadgeAward').objects

        group_id = uuid4()
        related = []
        for number in range(1, 4):
            room = classes.create(code=f'MIG{number}', name=f'迁移班{number}', academic_year='2026', owner_id=teacher.pk)
            campaign = campaigns.create(
                title='共同闯关', status='published', publication_group=group_id,
                course_id=course.pk, learning_class_id=room.pk, created_by_id=teacher.pk,
            )
            level = levels.create(campaign_id=campaign.pk, title='同一个关卡')
            question = questions.create(level_id=level.pk, question_type='short_answer', prompt='原题目')
            related.append((room, campaign, level, question))

        first, second, third = related
        enrollments.create(learning_class_id=first[0].pk, student_id=student.pk, status='inactive')
        enrollments.create(learning_class_id=second[0].pk, student_id=student.pk)
        enrollments.create(learning_class_id=first[0].pk, student_id=transferred.pk)
        old_records = []
        for sequence, (item, user) in enumerate([(first, student), (second, student), (second, transferred)], 1):
            detail = [{'prompt': '提交时的原题目', 'awarded': '0'}]
            old_records.append(attempts.create(
                level_id=item[2].pk, student_id=user.pk, attempt_number=1,
                answers={str(item[3].pk): f'旧答案{sequence}'}, result_details=detail,
                score=0, total_score=10, percentage=0,
            ))
        award = awards.create(campaign_id=second[1].pk, student_id=student.pk, code='first_clear', title='初次通关')
        executor = MigrationExecutor(connection)
        executor.migrate([self.current])
        migrated = executor.loader.project_state([self.current]).apps

        for original, (item, expected_class) in zip(
            old_records, [(first, first[0].pk), (second, second[0].pk), (second, None)], strict=True,
        ):
            record = migrated.get_model('challenge', 'ChallengeAttempt').objects.get(pk=original.pk)
            self.assertEqual(record.publication_id, item[1].pk)
            self.assertEqual(record.class_at_submission_id, expected_class)
            self.assertEqual(record.level_id, original.level_id)
            self.assertEqual(record.submitted_at, original.submitted_at)
            self.assertEqual(record.answers, original.answers)
            self.assertEqual(record.result_details, original.result_details)
        self.assertTrue(migrated.get_model('challenge', 'ChallengeBadgeAward').objects.filter(pk=award.pk).exists())
        current_campaigns = migrated.get_model('challenge', 'ChallengeCampaign').objects
        self.assertIsNone(current_campaigns.get(pk=second[1].pk).content_source_id)
        self.assertEqual(current_campaigns.get(pk=third[1].pk).content_source_id, first[1].pk)
