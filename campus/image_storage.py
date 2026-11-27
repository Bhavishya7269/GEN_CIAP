"""Event cover image storage (Vercel Blob, Supabase Storage, or database fallback)."""

import base64
import json
import os
from urllib.error import URLError
from urllib.request import Request, urlopen

from .event_themes import default_image_alt, generate_category_svg_bytes


def _upload_vercel_blob(filename, raw_bytes, content_type):
    token = os.getenv("BLOB_READ_WRITE_TOKEN", "").strip()
    if not token:
        return ""
    url = f"https://blob.vercel-storage.com/{filename}"
    req = Request(
        url,
        data=raw_bytes,
        method="PUT",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": content_type,
            "x-content-type": content_type,
            "x-add-random-suffix": "1",
        },
    )
    try:
        with urlopen(req, timeout=15) as resp:
            payload = json.load(resp)
            return payload.get("url", "")
    except (OSError, URLError, ValueError):
        return ""


def _upload_supabase(filename, raw_bytes, content_type):
    base = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    key = os.getenv("SUPABASE_SERVICE_KEY", "").strip()
    bucket = os.getenv("SUPABASE_BUCKET", "event-images").strip() or "event-images"
    if not base or not key:
        return ""
    obj_url = f"{base}/storage/v1/object/{bucket}/{filename}"
    req = Request(
        obj_url,
        data=raw_bytes,
        method="POST",
        headers={
            "Authorization": f"Bearer {key}",
            "apikey": key,
            "Content-Type": content_type,
            "x-upsert": "true",
        },
    )
    try:
        with urlopen(req, timeout=15) as resp:
            if 200 <= resp.status < 300:
                return f"{base}/storage/v1/object/public/{bucket}/{filename}"
    except (OSError, URLError):
        pass
    return ""


def store_event_image(event, raw_bytes, content_type, source, alt_text="", save=True):
    """Persist an event image to external free storage if configured, else DB base64."""
    ext = "svg" if "svg" in content_type else "jpg" if "jpeg" in content_type else "png"
    filename = f"events/{event.pk}-cover.{ext}"
    external_url = _upload_vercel_blob(filename, raw_bytes, content_type) or _upload_supabase(
        filename, raw_bytes, content_type
    )
    if external_url:
        event.image_url = external_url
        event.image_data = ""
    else:
        event.image_data = base64.b64encode(raw_bytes).decode("ascii")
        event.image_url = f"/events/{event.pk}/image.png"
    event.image_source = source
    event.image_alt = (alt_text or default_image_alt(event.category, event.title))[:300]
    if save:
        event.save(
            update_fields=["image_url", "image_alt", "image_data", "image_source"]
        )


def ensure_event_image(event):
    """Backfill an event with category fallback SVG art if it has no image yet."""
    if event.image_url and event.image_source:
        return
    if event.image_data and not event.image_source:
        event.image_source = "fallback"
        if not event.image_alt:
            event.image_alt = default_image_alt(event.category, event.title)
        event.save(update_fields=["image_source", "image_alt"])
        return
    if not event.image_url:
        svg_bytes = generate_category_svg_bytes(event.category, event.title)
        store_event_image(event, svg_bytes, "image/svg+xml", source="fallback")
