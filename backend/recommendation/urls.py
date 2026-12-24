"""Private Recommendation endpoint routes."""

from django.urls import path

from recommendation import views

app_name = "recommendation"
urlpatterns = [
    path("reading-events", views.ReadingEventBatchView.as_view(), name="reading-events"),
]
