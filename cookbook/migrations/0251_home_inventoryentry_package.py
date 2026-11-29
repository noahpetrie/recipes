from django.db import migrations, models


class Migration(migrations.Migration):
    """home fork: a pantry batch can say what it's packed in, how much is in each one, and when it was packed or frozen."""

    dependencies = [
        ('cookbook', '0250_home_inventoryentry_review'),
    ]

    operations = [
        migrations.AddField(model_name='inventoryentry', name='package', field=models.CharField(blank=True, default='', max_length=48)),
        migrations.AddField(model_name='inventoryentry', name='portion', field=models.CharField(blank=True, default='', max_length=32)),
        migrations.AddField(model_name='inventoryentry', name='packed_on', field=models.DateField(blank=True, null=True)),
    ]
