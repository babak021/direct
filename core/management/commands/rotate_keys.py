from django.core.management.base import BaseCommand
from django.db import transaction
from core.crypto import rotate


class Command(BaseCommand):
    help = "Re-encrypt every stored secret with the first FERNET_KEY (after adding a new key in front of the old one)"

    def handle(self, *a, **kw):
        from core.models import Setting
        from channels_.models import Account
        n = 0
        with transaction.atomic():
            for s in Setting.objects.filter(secret=True).exclude(value=""):
                s.value = rotate(s.value); s.save(update_fields=["value"]); n += 1
            for acc in Account.objects.exclude(secret=""):
                acc.secret = rotate(acc.secret); acc.save(update_fields=["secret"]); n += 1
        self.stdout.write(f"re-encrypted {n} secrets")
