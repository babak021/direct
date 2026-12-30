from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("channels_", "0002_account_avatar")]
    operations = [migrations.AlterField(model_name="account", name="avatar", field=models.URLField(blank=True, max_length=2000))]
