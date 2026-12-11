from django.db import migrations, models


class Migration(migrations.Migration):
    """Customer type (individual / company). Existing customers become "individual"; reversible."""

    dependencies = [
        ('customers', '0003_preferences_price_list_discount'),
    ]

    operations = [
        migrations.AddField(
            model_name='customer',
            name='customer_type',
            field=models.CharField(choices=[('individual', 'Individual'), ('company', 'Company')],
                                   default='individual', max_length=20),
        ),
    ]
