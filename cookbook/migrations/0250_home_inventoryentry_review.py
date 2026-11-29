from django.db import migrations, models


class Migration(migrations.Migration):
    """home fork: pantry batches added from a receipt remember what still needs checking (best-before, amount)."""

    dependencies = [
        ('cookbook', '0249_home_cooklog_decimal_servings'),
    ]

    operations = [
        migrations.AddField(
            model_name='inventoryentry',
            name='review',
            field=models.CharField(blank=True, default='', max_length=32),
        ),
    ]
