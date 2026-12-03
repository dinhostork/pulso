"""Private Opinion API routes."""

from django.urls import path

from .views import OpinionView, StoryOpinionsView, StoryParticipationView

app_name = "opinions"
urlpatterns = [
    path("stories/<str:story_id>/opinions", StoryOpinionsView.as_view(), name="story-opinions"),
    path(
        "stories/<str:story_id>/participation",
        StoryParticipationView.as_view(),
        name="participation",
    ),
    path("opinions/<str:opinion_id>", OpinionView.as_view(), name="opinion"),
]
