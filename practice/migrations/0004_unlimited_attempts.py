from django.core.validators import MinValueValidator
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('practice', '0003_alter_practice_knowledge_point'),
    ]

    operations = [
        migrations.AlterField(
            model_name='practice',
            name='max_attempts',
            field=models.PositiveSmallIntegerField(
                default=0,
                validators=[MinValueValidator(0)],
                verbose_name='最多尝试次数（0为不限）',
            ),
        ),
    ]
