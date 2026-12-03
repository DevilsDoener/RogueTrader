from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from accounts.throttle import expired_counters


class Command(BaseCommand):
    help = "Prune expired login throttle rows. Audit files are rotated separately."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Count rows without deleting.")

    def handle(self, *args, **options):
        days = getattr(settings, "LOGIN_THROTTLE_RETENTION_DAYS", 1)
        if not isinstance(days, int) or days < 1:
            raise CommandError("LOGIN_THROTTLE_RETENTION_DAYS must be a positive integer.")
        rows = expired_counters(timezone.now(), min_age=timedelta(days=days))
        if options["dry_run"]:
            self.stdout.write(f"Would prune {rows.count()} expired login throttle rows.")
        else:
            deleted, _ = rows.delete()
            self.stdout.write(f"Pruned {deleted} expired login throttle rows.")
