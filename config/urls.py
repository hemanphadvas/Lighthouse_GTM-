from django.conf import settings
from django.http import FileResponse
from django.urls import path, include
from django.contrib.auth.decorators import login_required

from accounts import views


def index(request):
    return FileResponse((settings.BASE_DIR / "frontend/index.html").open("rb"))


urlpatterns = [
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
