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

# On Vercel serverless, automatically apply any pending migrations and ensure sample events have images
if os.getenv("VERCEL"):
    try:
        from django.core.management import call_command
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor

        executor = MigrationExecutor(connection)
        if executor.migration_plan(executor.loader.graph.leaf_nodes()):
            call_command("migrate", interactive=False)
            call_command("seed_events")
    except Exception as exc:
        logging.getLogger("campus").warning("Serverless DB bootstrap check: %s", exc)
