from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [('core', '0007_securityevent')]

    operations = [
        migrations.AddField(model_name='notice', name='url', field=models.CharField(blank=True, max_length=200)),
    ]
