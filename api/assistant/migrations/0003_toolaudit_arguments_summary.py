from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('assistant', '0002_voice_reserve_and_request_limits')]

    operations = [
        migrations.AddField(
            model_name='toolaudit',
            name='arguments_summary',
            field=models.JSONField(db_default={}, default=dict),
        ),
    ]
