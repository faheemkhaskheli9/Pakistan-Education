from django.conf import settings


class StagingMiddleware:
    """Keep the staging site out of search results."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if settings.ENVIRONMENT != "production":
            response["X-Robots-Tag"] = "noindex, nofollow"
        return response
