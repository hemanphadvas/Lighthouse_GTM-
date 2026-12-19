import logging

from django.conf import settings
from django.db import DatabaseError, connection
from django.http import FileResponse, HttpResponse, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_safe
from django.urls import path, include
from django.contrib.auth.decorators import login_required

from accounts import views
from accounts import admin_dashboard


log = logging.getLogger(__name__)

DATABASE_HINTS = [
    ("password authentication failed", "Wrong database password in DATABASE_URL."),
    ("tenant or user not found", "Wrong user or project in DATABASE_URL. Copy it again from Supabase > Connect."),
    ("could not translate host", "Database host not found. Copy DATABASE_URL again from Supabase > Connect."),
    ("network is unreachable", "Database host unreachable. Use the Supabase pooler URL, not the direct connection."),
    ("timeout", "Database did not answer. Use the Supabase pooler URL, not the direct connection."),
]


@never_cache
@require_safe
def health(request):
    try:
        connection.ensure_connection()
    except DatabaseError as exc:
        log.error("healthz: cannot connect to database: %s", exc)
        text = str(exc).lower()
        hint = next((h for key, h in DATABASE_HINTS if key in text), "Cannot connect to the database. Check DATABASE_URL.")
        return JsonResponse({"status": "unavailable", "reason": hint}, status=503)
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM projects_project LIMIT 0")
            cursor.execute("SELECT 1 FROM accounts_user LIMIT 0")
    except DatabaseError as exc:
        log.error("healthz: tables missing: %s", exc)
        return JsonResponse({"status": "unavailable",
                             "reason": "Database tables are missing. Run: python manage.py migrate"}, status=503)
    return JsonResponse({"status": "ready"})


def server_error(request):
    if request.path.startswith("/api/"):
        return JsonResponse({"error": "Server error. Open /healthz/ to check the setup."}, status=500)
    return HttpResponse("Server error. Open /healthz/ to check the setup.", status=500, content_type="text/plain")


handler500 = server_error


@never_cache
def index(request):
    return FileResponse((settings.BASE_DIR / "frontend/index.html").open("rb"))


@never_cache
@ensure_csrf_cookie
def admin_index(request):
    return FileResponse((settings.BASE_DIR / "frontend/index.html").open("rb"))


urlpatterns = [
    path("healthz/", health),
    path("admin/", admin_index),
    path("api/admin/session/", admin_dashboard.session),
    path("api/admin/login/", admin_dashboard.login),
    path("api/admin/logout/", admin_dashboard.logout),
    path("api/admin/summary/", admin_dashboard.summary),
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
