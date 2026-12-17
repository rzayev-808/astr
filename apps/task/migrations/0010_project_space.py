import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('space', '0002_creator_as_member'),
        ('task', '0009_historicaltask'),
    ]

    operations = [
        migrations.AddField(
            model_name='project',
            name='space',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='project_space', to='space.space'),
        ),
    ]
