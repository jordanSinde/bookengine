from django.core.management.base import BaseCommand, CommandError

from ...services import expire_holds


class Command(BaseCommand):
    help = "Mark one bounded batch of expired booking holds."

    def add_arguments(self, parser):
        parser.add_argument("--batch-size", type=int, default=100)

    def handle(self, *args, **options):
        try:
            expired = expire_holds(batch_size=options["batch_size"])
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(self.style.SUCCESS(f"Expired {expired} holds."))
