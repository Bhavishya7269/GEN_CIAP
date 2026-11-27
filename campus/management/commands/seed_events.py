from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from campus.image_storage import ensure_event_image
from campus.models import Event

SAMPLES = [
    (
        "design-lab",
        "Design for Everyone",
        "Workshop",
        "Studio 2",
        "Explore inclusive design through a hands-on campus wayfinding exercise.",
    ),
    (
        "code-jam",
        "Campus Code Jam",
        "Tech",
        "Computing Lab",
        "Solve short programming challenges in pairs. All experience levels are welcome.",
    ),
    (
        "open-mic",
        "Courtyard Open Mic",
        "Music",
        "North Courtyard",
        "Share an acoustic set, play a song, or join the audience for an evening of student music.",
    ),
    (
        "nature",
        "Heritage Rhythm Showcase",
        "Cultural",
        "Main Auditorium",
        "Celebrate campus cultural traditions with stage performances, patterns, and festive art.",
    ),
    (
        "research",
        "Research Poster Exchange",
        "Seminar",
        "Library Hall",
        "Meet student researchers and discuss their projects in an informal seminar session.",
    ),
    (
        "chess",
        "Inter-Department Futsal & Athletics",
        "Sports",
        "University Ground",
        "Friendly team matches and track sprints open to all students.",
    ),
    (
        "film",
        "HackSprint 24h",
        "Hackathon",
        "Innovation Hub",
        "Build a working prototype overnight with mentors, snacks, and a live countdown.",
    ),
    (
        "careers",
        "Spring Campus Fest",
        "Social/Fest",
        "Central Lawn",
        "Food stalls, fairy lights, games, and music to welcome the new semester.",
    ),
]


class Command(BaseCommand):
    help = "Add eight fictional campus events covering diverse categories. Existing samples are preserved."

    def handle(self, **options):
        start = timezone.now().replace(hour=10, minute=0, second=0, microsecond=0)
        created = 0
        for index, (slug, title, category, venue, description) in enumerate(SAMPLES, 1):
            date = start + timedelta(days=index * 3)
            event, added = Event.objects.get_or_create(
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
            ensure_event_image(event)
            created += added
        # Backfill any other existing events missing an image
        for ev in Event.objects.filter(image_url=""):
            ensure_event_image(ev)
        self.stdout.write(f"Added {created} sample events.")
