from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("campus", "0003_access_control")]

    operations = [
        migrations.AddField(
            model_name="event",
            name="image_url",
            field=models.CharField(blank=True, default="", max_length=500),
        ),
        migrations.AddField(
            model_name="event",
            name="image_alt",
            field=models.CharField(blank=True, default="", max_length=300),
        ),
        migrations.AddField(
            model_name="event",
            name="image_data",
            field=models.TextField(blank=True, default=""),
        ),
    ]
