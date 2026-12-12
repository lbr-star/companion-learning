from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('evaluation', '0004_remove_evaluationreviewrequest_unique_result_student_review_request_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='evaluationcycledimension',
            name='created_at',
            field=models.DateTimeField(auto_now_add=True, null=True, verbose_name='创建时间'),
        ),
        migrations.AddField(
            model_name='evaluationcycledimension',
            name='updated_at',
            field=models.DateTimeField(auto_now=True, null=True, verbose_name='更新时间'),
        ),
    ]
