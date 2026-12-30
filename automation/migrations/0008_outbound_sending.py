from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("automation", "0007_rule_also_backlog")]
    operations = [migrations.AlterField(model_name="outbound", name="status", field=models.CharField(
        choices=[("pending", "در صف"), ("held", "نگه‌داشته"), ("sending", "در حال ارسال"), ("sent", "ارسال شد"), ("failed", "خطا"),
                 ("expired", "منقضی"), ("cancelled", "لغو")], db_index=True, default="pending", max_length=10))]
