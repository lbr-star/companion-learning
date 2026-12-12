import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('challenge', '0001_initial'),
        ('courses', '0002_course_catalog_hierarchy'),
    ]

    operations = [
        migrations.AddField(
            model_name='challengecampaign',
            name='knowledge_point',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name='challenge_campaigns',
                to='courses.knowledgepoint',
                verbose_name='关联三级知识点',
            ),
        ),
    ]
