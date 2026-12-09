from time import sleep

from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from apps.bookings.reservations import complete_bookings
from apps.bookings.services import expire_holds

from ...services import process_next_notification


class Command(BaseCommand):
    help = "Process expired holds, completed bookings and pending confirmation emails."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Run one bounded cycle and exit.")
        parser.add_argument("--batch-size", type=int, default=100)
        parser.add_argument("--poll-interval", type=int, default=5, help="Seconds between cycles.")

    def handle(self, *args, **options):
        batch_size = options["batch_size"]
        poll_interval = options["poll_interval"]
        if not 1 <= batch_size <= 500 or poll_interval < 1:
            raise CommandError("Use a batch size between 1 and 500 and a positive poll interval.")

        try:
            while True:
                close_old_connections()
                expired = expire_holds(batch_size=batch_size)
                completed = complete_bookings(batch_size=batch_size)
                processed = 0
                while processed < batch_size and process_next_notification():
                    processed += 1
                if options["once"] or expired or completed or processed:
                    self.stdout.write(
                        f"Expired holds: {expired}. Completed bookings: {completed}. "
                        f"Outbox entries processed: {processed}."
                    )
                if options["once"]:
                    return
                sleep(poll_interval)
        except KeyboardInterrupt:
            self.stdout.write("Worker stopped.")
