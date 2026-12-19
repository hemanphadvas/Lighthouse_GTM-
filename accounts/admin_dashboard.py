"""Password-protected, read-only customer overview for the product owner."""
import hashlib
import hmac
import json
import logging
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.debug import sensitive_variables
from django.views.decorators.http import require_GET, require_POST

from accounts.models import User
from projects.models import Activity, Project

log = logging.getLogger(__name__)
SESSION_KEY = "customer_dashboard_admin"
ADMIN_DASHBOARD_PASSWORD = "nikhilnavneet"


def _configured_password() -> str:
    return ADMIN_DASHBOARD_PASSWORD


def _fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def is_admin_session(request) -> bool:
    password = _configured_password()
    stored = request.session.get(SESSION_KEY, "")
    return bool(password and stored and hmac.compare_digest(stored, _fingerprint(password)))


def _error(message: str, status: int) -> JsonResponse:
    return JsonResponse({"error": message}, status=status)


def _client_ip(request) -> str:
    if settings.ON_RAILWAY:
        return request.headers.get("X-Real-IP") or request.META.get("REMOTE_ADDR", "unknown")
    return request.META.get("REMOTE_ADDR", "unknown")


@never_cache
@ensure_csrf_cookie
@require_GET
def session(request):
    if not _configured_password():
        return _error("Admin access is not configured on this deployment.", 503)
    if not is_admin_session(request):
        return _error("Admin sign-in required.", 401)
    return JsonResponse({"authenticated": True})


@never_cache
@sensitive_variables("data", "password")
@require_POST
def login(request):
    configured = _configured_password()
    if not configured:
        return _error("Admin access is not configured on this deployment.", 503)
    if len(request.body) > 2048 or request.content_type != "application/json":
        return _error("Invalid request.", 400)
    key = f"customer-admin-login:{_client_ip(request)}"
    cache.add(key, 0, 300)
    if cache.incr(key) > 10:
        log.warning("admin sign-in rate limit reached")
        return _error("Too many attempts. Try again in five minutes.", 429)
    try:
        data = json.loads(request.body)
        password = data.get("password") if isinstance(data, dict) else None
    except (json.JSONDecodeError, UnicodeDecodeError):
        password = None
    if not isinstance(password, str) or not hmac.compare_digest(password, configured):
        log.info("admin sign-in rejected")
        return _error("Incorrect admin password.", 401)
    request.session.cycle_key()
    request.session[SESSION_KEY] = _fingerprint(configured)
    request.session.set_expiry(1800)
    cache.delete(key)
    log.info("customer dashboard admin signed in")
    return JsonResponse({"authenticated": True})


@never_cache
@require_POST
def logout(request):
    if not is_admin_session(request):
        return _error("Admin sign-in required.", 401)
    request.session.pop(SESSION_KEY, None)
    request.session.modified = True
    log.info("customer dashboard admin signed out")
    return JsonResponse({"ok": True})


@never_cache
@require_GET
def summary(request):
    if not _configured_password():
        return _error("Admin access is not configured on this deployment.", 503)
    if not is_admin_session(request):
        return _error("Admin sign-in required.", 401)

    customers = User.objects.filter(is_staff=False, is_superuser=False)
    now = timezone.now()
    week_ago = now - timedelta(days=7)
    total_users = customers.count()
    logged_in_users = customers.filter(last_login__isnull=False).count()
    active_last_week = customers.filter(last_login__gte=week_ago).count()
    total_projects = Project.objects.filter(owner__is_staff=False, owner__is_superuser=False).count()

    user_rows = list(customers.order_by("-date_joined").values(
        "id", "email", "date_joined", "last_login", "is_active"
    )[:250])
    user_ids = [row["id"] for row in user_rows]
    project_rows = Project.objects.filter(owner_id__in=user_ids).order_by("-updated").values(
        "id", "owner_id", "name", "updated", "demo", "revision"
    )
    projects_by_user: dict[int, list[dict]] = {user_id: [] for user_id in user_ids}
    for project in project_rows:
        projects_by_user[project["owner_id"]].append({
            "id": str(project["id"]),
            "name": project["name"],
            "updated": project["updated"].isoformat(),
            "demo": project["demo"],
            "revision": project["revision"],
        })

    users = [{
        "email": row["email"],
        "joined": row["date_joined"].isoformat(),
        "last_login": row["last_login"].isoformat() if row["last_login"] else None,
        "active": row["is_active"],
        "projects": projects_by_user[row["id"]],
    } for row in user_rows]

    activity_rows = Activity.objects.filter(
        project__owner__is_staff=False, project__owner__is_superuser=False
    ).select_related("project", "project__owner").order_by("-created")[:30]
    activity = [{
        "email": item.project.owner.email,
        "project": item.project.name,
        "action": item.action,
        "revision": item.revision,
        "created": item.created.isoformat(),
    } for item in activity_rows]

    return JsonResponse({
        "generated_at": now.isoformat(),
        "totals": {
            "users": total_users,
            "logged_in": logged_in_users,
            "active_last_7_days": active_last_week,
            "projects": total_projects,
        },
        "users": users,
        "users_truncated": total_users > len(users),
        "recent_activity": activity,
    })
