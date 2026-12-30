import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [('automation', '0006_rule_resume_at_delete_postswitch')]

    operations = [
        migrations.AddField(model_name='rule', name='also', field=models.JSONField(blank=True, default=list)),
        migrations.CreateModel(
            name='Backlog',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('user_id', models.CharField(max_length=64)),
                ('username', models.CharField(blank=True, max_length=120)),
                ('comment_id', models.CharField(max_length=64)),
                ('commented_at', models.DateTimeField(db_index=True)),
                ('status', models.CharField(db_index=True, default='queued', max_length=8)),
                ('done_at', models.DateTimeField(blank=True, null=True)),
                ('rule', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='automation.rule')),
            ],
            options={'constraints': [models.UniqueConstraint(fields=('rule', 'user_id'), name='backlog_once_per_person')]},
        ),
    ]
