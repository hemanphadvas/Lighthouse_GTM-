import json
import logging

from django.contrib import auth
from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.debug import sensitive_variables
from django.views.decorators.http import require_GET, require_POST

from .models import User

log = logging.getLogger(__name__)


def error(message, status=400):
    return JsonResponse({"error": message}, status=status)


def csrf_error(request, reason=""):
    return error("Refresh this page and try again.", 403)


@never_cache
@ensure_csrf_cookie
@require_GET
def session(request):
    if not request.user.is_authenticated:
        return error("Please sign in.", 401)
    return JsonResponse({"email": request.user.email})


@sensitive_variables()
def credentials(request, register=False):
    if request.user.is_authenticated:
        return error("Sign out before switching accounts.", 409)
    address = request.META.get("REMOTE_ADDR")
    if settings.ON_RAILWAY:
        address = request.headers.get("X-Real-IP") or address
    key = f"auth:{address}"
    cache.add(key, 0, 60)
    if cache.incr(key) > 15:
        return error("Too many attempts. Try again in a minute.", 429)
    if request.content_type != "application/json" or len(request.body) > 8192:
        return error("Invalid request.")
    try:
        data = json.loads(request.body)
        email, password = data["email"], data["password"]
        if not isinstance(email, str) or not isinstance(password, str):
            raise ValueError
        email = email.strip().lower()
        validate_email(email)
        if len(email) > 254 or not 1 <= len(password) <= 128:
            raise ValueError
    except (ValueError, KeyError, TypeError, ValidationError, RecursionError):
        return error("Enter a valid email and password.")

    if register:
        try:
            validate_password(password, User(email=email))
            with transaction.atomic():
                user = User.objects.create_user(email, password)
        except ValidationError as exc:
            return error(exc.messages[0])
        except IntegrityError:
            log.info("signup rejected")
            return error("Unable to create account. Try signing in.", 409)
    else:
        user = auth.authenticate(request, email=email, password=password)
        if user is None:
            log.info("login rejected")
            return error("Incorrect email or password.", 401)
    auth.login(request, user)
    log.info("%s user_id=%s", "signup" if register else "login", user.pk)
    return JsonResponse({"email": user.email}, status=201 if register else 200)


@require_POST
def signup(request):
    return credentials(request, register=True)


@require_POST
def sign_in(request):
    return credentials(request)


@require_POST
def sign_out(request):
    user_id = request.user.pk
    auth.logout(request)
    log.info("logout user_id=%s", user_id)
    return JsonResponse({"ok": True})
