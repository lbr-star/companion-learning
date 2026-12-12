from django.core.validators import MinValueValidator
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('challenge', '0002_challengecampaign_knowledge_point'),
    ]

    operations = [
        migrations.AlterField(
            model_name='challengelevel',
            name='max_attempts',
            field=models.PositiveSmallIntegerField(
                default=0,
                validators=[MinValueValidator(0)],
                verbose_name='最多挑战次数（0为不限）',
            ),
        ),
    ]
