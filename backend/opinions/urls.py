"""Private Opinion API routes."""

from django.urls import path

from .engine_views import StoryPulseView
from .views import (
    OpinionRepliesView,
    OpinionView,
    ReplyView,
    ReportContentView,
    RepresentationView,
    StoryOpinionsView,
    StoryParticipationView,
)

app_name = "opinions"
urlpatterns = [
    path("stories/<str:story_id>/opinions", StoryOpinionsView.as_view(), name="story-opinions"),
    path("stories/<str:story_id>/pulse", StoryPulseView.as_view(), name="story-pulse"),
    path(
        "stories/<str:story_id>/participation",
        StoryParticipationView.as_view(),
        name="participation",
    ),
    path("opinions/<str:opinion_id>/replies", OpinionRepliesView.as_view(), name="replies"),
    path(
        "opinions/<str:opinion_id>/represents-me",
        RepresentationView.as_view(),
        name="represents-me",
    ),
    path("opinions/<str:opinion_id>", OpinionView.as_view(), name="opinion"),
    path(
        "opinions/<str:target_id>/report",
        ReportContentView.as_view(kind="opinion"),
        name="report-opinion",
    ),
    path(
        "replies/<str:target_id>/report",
        ReportContentView.as_view(kind="reply"),
        name="report-reply",
    ),
    path("replies/<str:reply_id>", ReplyView.as_view(), name="reply"),
]
