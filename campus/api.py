from django.http import JsonResponse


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
        )
    }


def schema(request):
    from pathlib import Path

    from django.http import FileResponse

    return FileResponse(
        (Path(__file__).resolve().parents[1] / "docs/openapi.json").open("rb"),
        content_type="application/json",
    )
