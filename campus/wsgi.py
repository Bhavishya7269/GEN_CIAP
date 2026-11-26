import logging
import os
import sys
from pathlib import Path

# Add project root to sys.path so 'campus' package is found regardless of invocation directory
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "campus.settings")

from django.core.wsgi import get_wsgi_application

application = get_wsgi_application()
app = application

# On Vercel serverless, ensure database tables exist (whether Neon or /tmp fallback)
if os.getenv("VERCEL"):
    try:
        from django.db import connection

        tables = connection.introspection.table_names()
        if "campus_event" not in tables:
            from django.core.management import call_command

            call_command("migrate", interactive=False)
            call_command("seed_events", interactive=False)
    except Exception as exc:
        logging.getLogger("campus").warning("Serverless DB bootstrap check: %s", exc)
