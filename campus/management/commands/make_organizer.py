from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Grant organizer access to an existing local account by its email."

    def add_arguments(self, parser):
        parser.add_argument("email")

    def handle(self, email, **kwargs):
        if not User.objects.filter(username=email.strip().lower()).update(
            is_staff=True
        ):
            raise CommandError("Create this account through the sign-up page first.")
        self.stdout.write("Organizer access granted.")
