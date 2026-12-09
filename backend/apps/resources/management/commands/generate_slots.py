from django.core.management.base import BaseCommand, CommandError

from ...calendar import BOOKING_HORIZON_DAYS
from ...services import generate_slots


class Command(BaseCommand):
    help = "Generate upcoming one-hour slots from the active resources' weekly schedules."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=BOOKING_HORIZON_DAYS)

    def handle(self, *args, **options):
        try:
            count = generate_slots(days=options["days"])
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(self.style.SUCCESS(f"Created {count} slots."))
