"""Central configuration for event categories, scene guides, colors, icons, and fallback SVG art."""

import base64
from html import escape

OFFICIAL_CATEGORIES = (
    "Tech",
    "Hackathon",
    "Workshop",
    "Cultural",
    "Music",
    "Dance",
    "Sports",
    "Seminar",
    "Competition",
    "Social/Fest",
    "Other",
)

# Category -> scene description, (gradient_start, gradient_end, accent), SVG icon path, SVG motif
CATEGORY_THEMES = {
    "Tech": {
        "scene": "glowing circuits, laptops, code, futuristic blue/teal tones",
        "colors": ("#0f4c81", "#0d9488", "#99f6e4"),
        "icon": "M9 3H5a2 2 0 00-2 2v4m6-6h10a2 2 0 012 2v4M9 3v18m0 0h10a2 2 0 002-2V9M9 21H5a2 2 0 01-2-2V9m0 0h18",
        "motif": (
            '<path d="M40 90 H180 L210 120 H300" stroke="rgba(153,246,228,0.22)" stroke-width="3" fill="none"/>'
            '<path d="M760 350 H600 L560 310 H470" stroke="rgba(153,246,228,0.22)" stroke-width="3" fill="none"/>'
            '<circle cx="300" cy="120" r="6" fill="rgba(153,246,228,0.35)"/>'
            '<circle cx="470" cy="310" r="6" fill="rgba(153,246,228,0.35)"/>'
            '<rect x="590" y="70" width="120" height="80" rx="10" stroke="rgba(255,255,255,0.16)" stroke-width="3" fill="rgba(255,255,255,0.05)"/>'
        ),
    },
    "Hackathon": {
        "scene": "teams at laptops late at night, neon, energy drinks, countdown clock motif",
        "colors": ("#311068", "#7c3aed", "#a3e635"),
        "icon": "M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z",
        "motif": (
            '<circle cx="640" cy="120" r="78" stroke="rgba(163,230,53,0.28)" stroke-width="4" stroke-dasharray="10 8" fill="none"/>'
            '<path d="M640 80 V120 L670 138" stroke="rgba(163,230,53,0.45)" stroke-width="4" stroke-linecap="round" fill="none"/>'
            '<path d="M90 310 L130 270 L90 230 M190 230 L150 270 L190 310" stroke="rgba(255,255,255,0.18)" stroke-width="5" stroke-linecap="round" fill="none"/>'
        ),
    },
    "Workshop": {
        "scene": "hands-on learning, whiteboard, tools, a small group at a table, warm bright tones",
        "colors": ("#c2410c", "#f59e0b", "#fef3c7"),
        "icon": "M14.7 6.3a1 1 0 000 1.4l1.6 1.6a1 1 0 001.4 0l3.77-3.77a6 6 0 01-7.94 7.94l-6.91 6.91a2.12 2.12 0 01-3-3l6.91-6.91a6 6 0 017.94-7.94l-3.76 3.76z",
        "motif": (
            '<rect x="70" y="75" width="170" height="110" rx="12" fill="rgba(255,255,255,0.1)" stroke="rgba(254,243,199,0.28)" stroke-width="3"/>'
            '<line x1="95" y1="110" x2="210" y2="110" stroke="rgba(254,243,199,0.3)" stroke-width="4"/>'
            '<line x1="95" y1="138" x2="180" y2="138" stroke="rgba(254,243,199,0.22)" stroke-width="4"/>'
            '<circle cx="660" cy="330" r="85" fill="rgba(255,255,255,0.08)"/>'
        ),
    },
    "Cultural": {
        "scene": "traditional patterns, colorful costumes and stage lights, festive warm colors, no identifiable real people",
        "colors": ("#9f1239", "#e11d48", "#fde047"),
        "icon": "M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01L12 2z",
        "motif": (
            '<circle cx="130" cy="120" r="70" stroke="rgba(253,224,71,0.24)" stroke-width="3" stroke-dasharray="6 6" fill="none"/>'
            '<circle cx="130" cy="120" r="42" stroke="rgba(253,224,71,0.3)" stroke-width="2" fill="none"/>'
            '<polygon points="640,40 540,320 740,320" fill="rgba(253,224,71,0.1)"/>'
            '<polygon points="220,40 120,320 320,320" fill="rgba(255,255,255,0.06)"/>'
        ),
    },
    "Music": {
        "scene": "stage, instruments, spotlights, sound waves",
        "colors": ("#4c1d95", "#db2777", "#fbcfe8"),
        "icon": "M9 18V5l12-2v13M9 18a3 3 0 11-6 0 3 3 0 016 0zm12-2a3 3 0 11-6 0 3 3 0 016 0z",
        "motif": (
            '<path d="M50 260 Q140 180 230 260 T410 260 T590 260 T760 260" stroke="rgba(251,207,232,0.28)" stroke-width="4" fill="none"/>'
            '<path d="M50 300 Q140 220 230 300 T410 300 T590 300 T760 300" stroke="rgba(251,207,232,0.18)" stroke-width="3" fill="none"/>'
            '<polygon points="660,0 560,360 760,360" fill="rgba(255,255,255,0.08)"/>'
        ),
    },
    "Dance": {
        "scene": "dancers in motion shown as silhouettes, stage lights",
        "colors": ("#701a75", "#ec4899", "#f5d0fe"),
        "icon": "M5 3v4M3 5h4M6 17v4m-2-2h4m5-16l2.286 6.857L21 12l-5.714 2.143L13 21l-2.286-6.857L5 12l5.714-2.143L13 3z",
        "motif": (
            '<polygon points="180,0 60,380 300,380" fill="rgba(245,208,254,0.1)"/>'
            '<polygon points="620,0 500,380 740,380" fill="rgba(245,208,254,0.1)"/>'
            '<path d="M80 340 C220 260, 580 260, 720 340" stroke="rgba(255,255,255,0.2)" stroke-width="3" fill="none"/>'
        ),
    },
    "Sports": {
        "scene": "field, ball, medals, motion lines, energetic green/orange tones",
        "colors": ("#15803d", "#ea580c", "#fef08a"),
        "icon": "M12 22c5.523 0 10-4.477 10-10S17.523 2 12 2 2 6.477 2 12s4.477 10 10 10zm0-10l4-4m-4 4l-4-4m4 4v6",
        "motif": (
            '<line x1="40" y1="120" x2="220" y2="120" stroke="rgba(254,240,138,0.28)" stroke-width="5" stroke-linecap="round"/>'
            '<line x1="70" y1="145" x2="260" y2="145" stroke="rgba(254,240,138,0.2)" stroke-width="4" stroke-linecap="round"/>'
            '<circle cx="650" cy="310" r="95" stroke="rgba(255,255,255,0.18)" stroke-width="4" fill="rgba(255,255,255,0.06)"/>'
        ),
    },
    "Seminar": {
        "scene": "podium, projector screen, audience seats, calm professional tones",
        "colors": ("#1e3a8a", "#0284c7", "#bae6fd"),
        "icon": "M12 14l9-5-9-5-9 5 9 5zm0 0l6.16-3.422a12.083 12.083 0 01.665 6.479A11.952 11.952 0 0012 20.055a11.952 11.952 0 00-6.824-2.998 12.078 12.078 0 01.665-6.479L12 14z",
        "motif": (
            '<rect x="540" y="70" width="190" height="120" rx="8" fill="rgba(186,230,253,0.12)" stroke="rgba(186,230,253,0.26)" stroke-width="3"/>'
            '<rect x="90" y="290" width="90" height="110" rx="6" fill="rgba(255,255,255,0.1)"/>'
        ),
    },
    "Competition": {
        "scene": "trophy, podium, spotlight, bold gold tones",
        "colors": ("#92400e", "#d97706", "#fef08a"),
        "icon": "M8 21h8m-4-4v4m-5-9a5 5 0 0010 0V4H7v8zm-3-6h3m10 0h3",
        "motif": (
            '<polygon points="400,0 240,420 560,420" fill="rgba(254,240,138,0.09)"/>'
            '<rect x="90" y="310" width="70" height="90" rx="6" fill="rgba(255,255,255,0.1)"/>'
            '<rect x="170" y="275" width="70" height="125" rx="6" fill="rgba(254,240,138,0.16)"/>'
            '<rect x="250" y="330" width="70" height="70" rx="6" fill="rgba(255,255,255,0.08)"/>'
        ),
    },
    "Social/Fest": {
        "scene": "lights, balloons, confetti, stalls, party mood",
        "colors": ("#5b21b6", "#f43f5e", "#fde047"),
        "icon": "M5 3v4M3 5h4M6 17v4m-2-2h4m5-16l2.286 6.857L21 12l-5.714 2.143L13 21l-2.286-6.857L5 12l5.714-2.143L13 3z",
        "motif": (
            '<path d="M0 60 Q200 130 400 60 T800 60" stroke="rgba(253,224,71,0.35)" stroke-width="3" fill="none"/>'
            '<circle cx="150" cy="86" r="10" fill="rgba(253,224,71,0.45)"/>'
            '<circle cx="300" cy="92" r="10" fill="rgba(255,255,255,0.35)"/>'
            '<circle cx="500" cy="88" r="10" fill="rgba(253,224,71,0.45)"/>'
            '<circle cx="650" cy="92" r="10" fill="rgba(255,255,255,0.35)"/>'
        ),
    },
    "Other": {
        "scene": "neutral festive poster style",
        "colors": ("#4338ca", "#6366f1", "#e0e7ff"),
        "icon": "M5 3v4M3 5h4M6 17v4m-2-2h4m5-16l2.286 6.857L21 12l-5.714 2.143L13 21l-2.286-6.857L5 12l5.714-2.143L13 3z",
        "motif": '<circle cx="640" cy="110" r="110" fill="rgba(255,255,255,0.08)"/>',
    },
}

ALIASES = {
    "technology": "Tech",
    "design": "Workshop",
    "arts": "Cultural",
    "environment": "Other",
    "academics": "Seminar",
    "games": "Competition",
    "film": "Cultural",
    "careers": "Seminar",
    "social": "Social/Fest",
    "fest": "Social/Fest",
}


def resolve_category(category):
    raw = (category or "").strip()
    if not raw:
        return "Other"
    for official in OFFICIAL_CATEGORIES:
        if raw.casefold() == official.casefold():
            return official
    return ALIASES.get(raw.casefold(), "Other")


def get_category_theme(category):
    key = resolve_category(category)
    return key, CATEGORY_THEMES[key]


def default_image_alt(category, title):
    cat = (category or "Event").strip() or "Event"
    return f"Illustration for the {cat} event {title}"[:300]


def build_image_prompt(title, category, short_description):
    resolved, theme = get_category_theme(category)
    scene = theme["scene"]
    mood = (short_description or "").strip()[:180] or "vibrant university campus event"
    return (
        f"Vibrant poster-style illustration for a college {resolved} event called '{title}'. "
        f"Scene: {scene}. "
        f"Mood from: '{mood}'. "
        "No text, no words, no letters, no logos, no real people's faces, no copyrighted characters, no offensive content."
    )


def generate_category_svg_bytes(category, title=""):
    resolved, theme = get_category_theme(category)
    g1, g2, accent = theme["colors"]
    icon_path = theme["icon"]
    motif = theme["motif"]
    safe_label = escape(default_image_alt(category or resolved, title or resolved))
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 450" role="img" aria-label="{safe_label}">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{g1}"/>
      <stop offset="100%" stop-color="{g2}"/>
    </linearGradient>
    <linearGradient id="gloss" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="rgba(255,255,255,0.16)"/>
      <stop offset="100%" stop-color="rgba(255,255,255,0)"/>
    </linearGradient>
  </defs>
  <rect width="800" height="450" fill="url(#bg)"/>
  <circle cx="110" cy="390" r="120" fill="rgba(255,255,255,0.06)"/>
  <circle cx="700" cy="70" r="130" fill="rgba(255,255,255,0.06)"/>
  {motif}
  <rect width="800" height="180" fill="url(#gloss)"/>
  <g transform="translate(352,155) scale(4)" stroke="{accent}" stroke-width="1.6" fill="none" stroke-linecap="round" stroke-linejoin="round">
    <path d="{icon_path}"/>
  </g>
  <circle cx="400" cy="340" r="5" fill="{accent}" opacity="0.75"/>
  <circle cx="420" cy="340" r="3.5" fill="{accent}" opacity="0.5"/>
  <circle cx="380" cy="340" r="3.5" fill="{accent}" opacity="0.5"/>
</svg>"""
    return svg.encode("utf-8")


def generate_category_svg_b64(category, title=""):
    return base64.b64encode(generate_category_svg_bytes(category, title)).decode("ascii")
