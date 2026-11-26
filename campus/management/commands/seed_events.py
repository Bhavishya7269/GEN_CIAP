from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from campus.models import Event

SAMPLES = [
    (
        "design-lab",
        "Design for Everyone",
        "Design",
        "Studio 2",
        "Explore inclusive design through a hands-on campus wayfinding exercise.",
    ),
    (
        "code-jam",
        "Campus Code Jam",
        "Technology",
        "Computing Lab",
        "Solve short programming challenges in pairs. All experience levels are welcome.",
    ),
    (
        "open-mic",
        "Courtyard Open Mic",
        "Arts",
        "North Courtyard",
        "Share a poem, play a song, or join the audience for an evening of student performances.",
    ),
    (
        "nature",
        "Campus Biodiversity Walk",
        "Environment",
        "Botanical Garden",
        "Join a guided walk and record the plant species found along the garden paths.",
    ),
    (
        "research",
        "Research Poster Exchange",
        "Academics",
        "Library Hall",
        "Meet student researchers and discuss their projects in an informal poster session.",
    ),
    (
        "chess",
        "Saturday Chess Social",
        "Games",
        "Student Commons",
        "Play friendly timed games with other students. Boards and introductory guidance are provided.",
    ),
    (
        "film",
        "Short Film Evening",
        "Film",
        "Media Theatre",
        "Watch student short films and join a discussion with their creators.",
    ),
    (
        "careers",
        "First Interview Workshop",
        "Careers",
        "Seminar Room B",
        "Practise interview questions in small groups and exchange constructive feedback.",
    ),
]


class Command(BaseCommand):
    help = "Add eight fictional campus events with future dates. Existing samples are preserved."

    def handle(self, **options):
        start = timezone.now().replace(hour=10, minute=0, second=0, microsecond=0)
        created = 0
        for index, (slug, title, category, venue, description) in enumerate(SAMPLES, 1):
            date = start + timedelta(days=index * 3)
            _, added = Event.objects.get_or_create(
                seed_slug=slug,
                defaults=dict(
                    title=title,
                    description=description,
                    category=category,
                    venue=venue,
                    capacity=20 + index * 5,
                    starts_at=date,
                    deadline=date - timedelta(hours=12),
                ),
            )
            created += added
        self.stdout.write(f"Added {created} sample events.")
