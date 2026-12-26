"""The wire forms of For you and of the reader's preferences (docs/contracts/recommendation)."""

from django.conf import settings

from api.http import PageQuerySerializer
from reading.serializers import serialize_story_card
from recommendation.application.for_you import ForYouPage
from recommendation.application.preferences import ReaderPreferences
from recommendation.domain.areas import InterestArea
from recommendation.domain.preferences import PreferenceState

ORDERING = "for_you_v1"
PREFERENCE_FIELDS = ("state", "areas", "notice_version")


class ForYouQuerySerializer(PageQuerySerializer):
    pass


def serialize_for_you_page(page: ForYouPage) -> dict:
    """The Story facts of Latest, plus why each card is there on a personalized page."""

    return {
        "ordering": ORDERING,
        "personalized": page.personalized,
        "results": [
            {
                **serialize_story_card(card.story, bookmarked=card.bookmarked),
                "recommendation": {
                    "reason": card.ranked.reason.value,
                    "area": None if card.ranked.area is None else card.ranked.area.value,
                }
                if page.personalized
                else None,
            }
            for card in page.cards
        ],
        "next_cursor": page.next_cursor,
    }


class InvalidPreferences(ValueError):
    """The request changes nothing; `fields` says why."""

    def __init__(self, fields: dict[str, list[str]]):
        super().__init__("invalid preferences")
        self.fields = fields


def serialize_preferences(preferences: ReaderPreferences) -> dict:
    return {
        "state": preferences.state.value,
        "areas": [area.value for area in preferences.areas],
        "notice_version": preferences.notice_version,
        "notice_seen": preferences.notice_seen,
        "available_areas": [area.value for area in InterestArea],
    }


def _member(enum, value):
    return enum(value) if isinstance(value, str) and value in tuple(enum) else None


def parse_preferences(data: dict) -> dict:
    """The arguments of `update_preferences`, or `InvalidPreferences` with every problem."""

    errors = {str(name): ["Unknown field."] for name in data if name not in PREFERENCE_FIELDS}
    if not data:
        errors["body"] = [f"Expected at least one of: {', '.join(PREFERENCE_FIELDS)}."]
    changes = {}
    if "state" in data:
        changes["state"] = _member(PreferenceState, data["state"])
        if changes["state"] is None:
            errors["state"] = [f"Must be {' or '.join(PreferenceState)}."]
    if "areas" in data:
        if not isinstance(data["areas"], list):
            errors["areas"] = ["Expected a list."]
        else:
            areas = [_member(InterestArea, value) for value in data["areas"]]
            if None in areas:
                errors["areas"] = ["Unknown area."]
            elif len(set(areas)) != len(areas):
                errors["areas"] = ["An area is repeated."]
            changes["areas"] = areas
    if "notice_version" in data:
        version, current = data["notice_version"], settings.RECOMMENDATION_NOTICE_VERSION
        # The type check keeps `true` from acknowledging version 1.
        if type(version) is not int or version != current:
            errors["notice_version"] = [f"Must be the current version, {current}."]
        changes["acknowledge_notice"] = True
    if errors:
        raise InvalidPreferences(errors)
    return changes
