"""Private Recommendation endpoint routes."""

from django.urls import path

from recommendation import views

app_name = "recommendation"
urlpatterns = [
    path("feed/for-you", views.ForYouView.as_view(), name="for-you"),
    path("reading-events", views.ReadingEventBatchView.as_view(), name="reading-events"),
    path(
        "recommendation/preferences",
        views.PreferencesView.as_view(),
        name="recommendation-preferences",
    ),
    path(
        "recommendation/dismissals/<str:story_id>",
        views.DismissalView.as_view(),
        name="recommendation-dismissal",
    ),
    path("recommendation/reset", views.ResetView.as_view(), name="recommendation-reset"),
]
