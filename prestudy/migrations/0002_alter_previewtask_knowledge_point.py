import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('prestudy', '0001_initial'),
        ('courses', '0002_course_catalog_hierarchy'),
    ]

    operations = [
        migrations.AlterField(
            model_name='previewtask',
            name='knowledge_point',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name='preview_tasks',
                to='courses.knowledgepoint',
            ),
        ),
    ]
