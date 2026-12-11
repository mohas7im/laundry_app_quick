from django.db import migrations, models


class Migration(migrations.Migration):
    """
    Customer type (individual / company). Existing customers become "individual"; reversible.
    The column keeps a database default, so a server still on the previous version can go on
    adding customers while the new version is being put live.
    """

    dependencies = [
        ('customers', '0003_preferences_price_list_discount'),
    ]

    operations = [
        migrations.AddField(
            model_name='customer',
            name='customer_type',
            field=models.CharField(choices=[('individual', 'Individual'), ('company', 'Company')],
                                   db_default='individual', default='individual', max_length=20),
        ),
    ]
