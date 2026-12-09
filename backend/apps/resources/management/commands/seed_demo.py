from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError

from ...demo import seed_demo


class Command(BaseCommand):
    help = "Populate the local database with fictional BookEngine accounts and venues."

    def handle(self, *args, **options):
        if not settings.DEMO_PASSWORD:
            raise CommandError(
                "Set DEMO_PASSWORD in backend/.env before creating the local demo accounts."
            )
        try:
            accounts, resources, slots, bookings, closures = seed_demo(settings.DEMO_PASSWORD)
        except ValidationError as exc:
            raise CommandError(" ".join(exc.messages)) from exc
        except IntegrityError as exc:
            constraint = getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None)
            if constraint != "resources_resource_slug_key":
                raise
            raise CommandError("An existing resource already uses a reserved demo slug.") from exc
        self.stdout.write(
            self.style.SUCCESS(
                f"Created {accounts} accounts, {resources} resources, {slots} upcoming slots, "
                f"{bookings} bookings and {closures} closures."
            )
        )
