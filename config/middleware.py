from django.conf import settings
from django.http import HttpResponse, JsonResponse


def config_errors(get_response):
    """Answer every request with the missing settings instead of crashing the function."""
    def middleware(request):
        if settings.CONFIG_ERRORS:
            if request.path.startswith("/api/"):
                return JsonResponse({"error": "Not configured: " + "; ".join(settings.CONFIG_ERRORS)}, status=503)
            lines = "\n".join(f"- {error}" for error in settings.CONFIG_ERRORS)
            return HttpResponse(
                "Lighthouse GTM is not configured.\n\n" + lines + "\n\n"
                "Add the missing values in Vercel > Settings > Environment Variables "
                "for this environment (Production and Preview), then redeploy.\n",
                status=503, content_type="text/plain; charset=utf-8",
            )
        return get_response(request)
    return middleware
