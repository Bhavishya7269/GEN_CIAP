from django.db import migrations


def protect(apps, editor):
    if editor.connection.vendor != "postgresql":
        return
    # This dedicated project has one trusted Django database role. The browser
    # never connects to Postgres. New roles receive no application row policy.
    for table in editor.connection.introspection.table_names():
        if (
            table.startswith(("campus_", "auth_", "django_"))
            and table != "django_migrations"
        ):
            name = editor.quote_name(table)
            editor.execute(f"REVOKE ALL ON TABLE {name} FROM PUBLIC")
            editor.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
            editor.execute(
                f"CREATE POLICY app_server ON {name} TO CURRENT_USER USING (true) WITH CHECK (true)"
            )
            editor.execute(f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY")


class Migration(migrations.Migration):
    dependencies = [
        ("campus", "0002_delivery_aiquota_apikey_confirmation_attempt_and_more"),
        ("sessions", "0001_initial"),
        ("auth", "0012_alter_user_first_name_max_length"),
    ]
    operations = [migrations.RunPython(protect)]
