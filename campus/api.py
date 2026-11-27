import base64

from django.http import HttpResponse, JsonResponse


def failure(status, message):
    return JsonResponse({"data": None, "error": {"message": message}}, status=status)


def csrf_error(request, reason=""):
    if request.path.startswith("/api/"):
        return failure(403, "Refresh your session and provide a valid CSRF token.")
    from django.shortcuts import render

    return render(
        request,
        "error.html",
        {"message": "Your form expired. Reload the page and try again."},
        status=403,
    )


def serialize(event):
    return {
        name: getattr(event, name)
        for name in (
            "id",
            "title",
            "description",
            "venue",
            "category",
            "starts_at",
            "deadline",
            "capacity",
            "cancelled",
            "location_url",
            "image_url",
            "image_alt",
            "image_source",
        )
    }


def fallback_preview(request):
    """Render an on-the-fly category fallback SVG for live admin form previews."""
    from .event_themes import generate_category_svg_bytes

    category = request.GET.get("category", "Other")
    title = request.GET.get("title", "")
    svg = generate_category_svg_bytes(category, title)
    response = HttpResponse(svg, content_type="image/svg+xml")
    response["Cache-Control"] = "public, max-age=3600"
    return response


def schema(request):
    from pathlib import Path

    from django.http import FileResponse

    return FileResponse(
        (Path(__file__).resolve().parents[1] / "docs/openapi.json").open("rb"),
        content_type="application/json",
    )


def swagger_ui(request):
    """Serve a simple Swagger UI page for the API documentation."""
    from django.http import HttpResponse

    html = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>API Docs — College Event Registration and Notification System</title>
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5/swagger-ui.css">
  <style>body{margin:0}.topbar{display:none}</style>
</head>
<body>
<div id="swagger-ui"></div>
<script src="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5/swagger-ui-bundle.js"></script>
<script>
SwaggerUIBundle({
  url:'/api/v1/openapi.json',
  dom_id:'#swagger-ui',
  presets:[SwaggerUIBundle.presets.apis,SwaggerUIBundle.SwaggerUIStandalonePreset],
  layout:'BaseLayout',
  deepLinking:true,
  validatorUrl:null,
});
</script>
</body>
</html>"""
    return HttpResponse(html, content_type="text/html")


def image_serve(request, pk):
    """Serve a stored event cover image (PNG or SVG) from the database."""
    from django.shortcuts import get_object_or_404

    from .models import Event

    event = get_object_or_404(Event, pk=pk)
    if not event.image_data:
        return HttpResponse(status=404)
    img_bytes = base64.b64decode(event.image_data)
    # Auto-detect SVG vs PNG
    if img_bytes[:4] == b"<svg" or img_bytes[:5] == b"<?xml":
        content_type = "image/svg+xml"
    else:
        content_type = "image/png"
    response = HttpResponse(img_bytes, content_type=content_type)
    response["Cache-Control"] = "public, max-age=86400"
    return response

