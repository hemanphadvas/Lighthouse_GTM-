from django.urls import path

from . import views

urlpatterns = [
    path("", views.listing),
    path("analyze/", views.create),
    path("<uuid:pk>/", views.detail),
    path("<uuid:pk>/download/<str:kind>/", views.download),
    path("<uuid:pk>/<str:action>/", views.change),
]
