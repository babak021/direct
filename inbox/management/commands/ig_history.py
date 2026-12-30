from django.core.management.base import BaseCommand
from channels_.models import Account
from inbox.ig import sync


class Command(BaseCommand):
    help = "Import every Instagram conversation the provider can list into the inbox (safe to re-run)"

    def handle(self, *a, **kw):
        for acc in Account.objects.filter(kind="ig", active=True):
            n, left = sync(acc, full=True)
            self.stdout.write(f"{acc.username}: {n} conversations, {left} waiting for an answer")
