from django.core.management.base import BaseCommand, CommandError

from ...models import User


class Command(BaseCommand):
    help = "Set the application role of an existing account."

    def add_arguments(self, parser):
        parser.add_argument("email")
        parser.add_argument("role", choices=User.Role.values)

    def handle(self, *args, **options):
        email = User.objects.normalize_email(options["email"])
        role = options["role"]
        if not User.objects.filter(email=email).update(role=role):
            raise CommandError("No account matches that email.")
        self.stdout.write(self.style.SUCCESS(f"Account role set to {role}."))
