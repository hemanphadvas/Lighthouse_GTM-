from django.conf import settings
from django.db import DatabaseError, connection
from django.http import FileResponse, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe
from django.urls import path, include
from django.contrib.auth.decorators import login_required

from accounts import views


@never_cache
@require_safe
def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM projects_project LIMIT 0")
    except DatabaseError:
        return JsonResponse({"status": "unavailable"}, status=503)
    return JsonResponse({"status": "ready"})


@never_cache
def index(request):
    return FileResponse((settings.BASE_DIR / "frontend/index.html").open("rb"))


urlpatterns = [
    path("healthz/", health),
    path("api/projects/", include("projects.urls")),
    path("login/", index),
    path("signup/", index),
    path("", index),
    path("app/", login_required(index, login_url="/login/")),
    path("api/session/", views.session),
    path("api/signup/", views.signup),
    path("api/login/", views.sign_in),
    path("api/logout/", views.sign_out),
]
