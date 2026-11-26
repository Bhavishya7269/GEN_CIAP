from django.core.management.base import BaseCommand

from campus.jobs import maintain


class Command(BaseCommand):
    help = "Run one bounded batch of webhook retries and student reminders."

    def handle(self, **options):
        maintain()
