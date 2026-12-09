from django.core.management.base import BaseCommand, CommandError

from apps.bookings.errors import BookingError
from apps.lab.runner import clean_abandoned_fixtures


class Command(BaseCommand):
    help = "Remove abandoned BookEngine lab fixtures while no lab run is active."

    def handle(self, *args, **options):
        try:
            count = clean_abandoned_fixtures()
        except BookingError as exc:
            raise CommandError(exc.data["message"]) from exc
        self.stdout.write(self.style.SUCCESS(f"Removed {count} lab fixture(s)."))
