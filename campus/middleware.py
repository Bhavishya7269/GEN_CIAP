class PrivateAPIResponses:
    """Prevent shared caches from retaining personalized or single-display responses."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if (
            request.path.startswith("/api/")
            or getattr(request, "user", None)
            and request.user.is_authenticated
        ):
            response["Cache-Control"] = "private, no-store"
        return response
