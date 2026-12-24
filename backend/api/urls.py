"""API route registry."""

from django.urls import include, path

app_name = "api"
urlpatterns = [
    path("auth/", include("accounts.urls")),
    path("", include("reading.urls")),
    path("", include("news.urls")),
    path("", include("opinions.urls")),
    path("", include("recommendation.urls")),
]
