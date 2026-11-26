import base64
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

# Category → (gradient start, gradient end, accent, icon path)
CATEGORY_THEMES = {
    "Design": ("#7c3aed", "#a855f7", "#ddd6fe", "M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01L12 2z"),
    "Technology": ("#059669", "#10b981", "#d1fae5", "M9 3H5a2 2 0 00-2 2v4m6-6h10a2 2 0 012 2v4M9 3v18m0 0h10a2 2 0 002-2V9M9 21H5a2 2 0 01-2-2V9m0 0h18"),
    "Arts": ("#db2777", "#f43f5e", "#fce7f3", "M4.318 6.318a4.5 4.5 0 000 6.364L12 20.364l7.682-7.682a4.5 4.5 0 00-6.364-6.364L12 7.636l-1.318-1.318a4.5 4.5 0 00-6.364 0z"),
    "Environment": ("#16a34a", "#22c55e", "#dcfce7", "M5 3v4M3 5h4M6 17v4m-2-2h4m5-16l2.286 6.857L21 12l-5.714 2.143L13 21l-2.286-6.857L5 12l5.714-2.143L13 3z"),
    "Academics": ("#d97706", "#f59e0b", "#fef3c7", "M12 14l9-5-9-5-9 5 9 5zm0 0l6.16-3.422a12.083 12.083 0 01.665 6.479A11.952 11.952 0 0012 20.055a11.952 11.952 0 00-6.824-2.998 12.078 12.078 0 01.665-6.479L12 14z"),
    "Games": ("#2563eb", "#3b82f6", "#dbeafe", "M14.828 14.828a4 4 0 01-5.656 0M9 10h.01M15 10h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"),
    "Film": ("#7c3aed", "#8b5cf6", "#ede9fe", "M15 10l4.553-2.669A1 1 0 0121 8.232v7.536a1 1 0 01-1.447.9L15 14M5 18h8a2 2 0 002-2V8a2 2 0 00-2-2H5a2 2 0 00-2 2v8a2 2 0 002 2z"),
    "Careers": ("#0891b2", "#06b6d4", "#cffafe", "M21 13.255A23.931 23.931 0 0112 15c-3.183 0-6.22-.62-9-1.745M16 6V4a2 2 0 00-2-2h-4a2 2 0 00-2 2v2m4 6h.01M5 20h14a2 2 0 002-2V8a2 2 0 00-2-2H5a2 2 0 00-2 2v10a2 2 0 002 2z"),
}

DEFAULT_THEME = ("#6366f1", "#8b5cf6", "#e0e7ff", "M5 3v4M3 5h4M6 17v4m-2-2h4m5-16l2.286 6.857L21 12l-5.714 2.143L13 21l-2.286-6.857L5 12l5.714-2.143L13 3z")


def generate_svg_cover(category, title):
    """Return base64-encoded SVG poster art for the given category."""
    g1, g2, accent, icon_path = CATEGORY_THEMES.get(category, DEFAULT_THEME)
    # Escape title for SVG text (not used in image, only in aria label)
    safe_title = title[:30].replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 450" role="img" aria-label="{safe_title}">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{g1}"/>
      <stop offset="100%" stop-color="{g2}"/>
    </linearGradient>
    <linearGradient id="glow" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="rgba(255,255,255,0.18)"/>
      <stop offset="100%" stop-color="rgba(255,255,255,0)"/>
    </linearGradient>
  </defs>
  <!-- Background -->
  <rect width="800" height="450" fill="url(#bg)"/>
  <!-- Geometric accent circles -->
  <circle cx="650" cy="80" r="140" fill="rgba(255,255,255,0.07)"/>
  <circle cx="680" cy="110" r="85" fill="rgba(255,255,255,0.09)"/>
  <circle cx="130" cy="380" r="110" fill="rgba(255,255,255,0.06)"/>
  <circle cx="80" cy="350" r="60" fill="rgba(255,255,255,0.08)"/>
  <!-- Abstract diagonal stripe -->
  <polygon points="0,320 800,180 800,230 0,380" fill="rgba(255,255,255,0.05)"/>
  <polygon points="0,260 800,100 800,140 0,310" fill="rgba(255,255,255,0.04)"/>
  <!-- Top gloss -->
  <rect width="800" height="200" fill="url(#glow)"/>
  <!-- Icon (scaled SVG path, centered) -->
  <g transform="translate(376,183) scale(4.2)" stroke="{accent}" stroke-width="1.5" fill="none" stroke-linecap="round" stroke-linejoin="round">
    <path d="{icon_path}"/>
  </g>
  <!-- Accent dot cluster -->
  <circle cx="400" cy="340" r="6" fill="{accent}" opacity="0.7"/>
  <circle cx="420" cy="340" r="4" fill="{accent}" opacity="0.5"/>
  <circle cx="380" cy="340" r="4" fill="{accent}" opacity="0.5"/>
  <circle cx="400" cy="360" r="3" fill="{accent}" opacity="0.4"/>
</svg>"""
    return base64.b64encode(svg.encode("utf-8")).decode("ascii")


class Command(BaseCommand):
    help = "Add eight fictional campus events with future dates. Existing samples are preserved."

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
            # Backfill SVG cover for events that have no image yet
            if not event.image_data:
                event.image_data = generate_svg_cover(category, title)
                event.image_url = f"/events/{event.pk}/image.png"
                event.image_alt = f"Illustrated cover for {title} — {category}"
                event.save(update_fields=["image_data", "image_url", "image_alt"])
            created += added
        self.stdout.write(f"Added {created} sample events.")
