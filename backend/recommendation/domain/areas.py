"""The fixed interest areas a reader may choose (D-4, ADR-0019)."""

from enum import StrEnum


class InterestArea(StrEnum):
    """Declaration order is the order every client shows."""

    WORLD_POLITICS = "WORLD_POLITICS"
    WAR_CONFLICT = "WAR_CONFLICT"
    CRIME_JUSTICE = "CRIME_JUSTICE"
    BUSINESS_ECONOMY = "BUSINESS_ECONOMY"
    TECHNOLOGY = "TECHNOLOGY"
    SCIENCE_ENVIRONMENT = "SCIENCE_ENVIRONMENT"
    HEALTH = "HEALTH"
    CULTURE_SPORT = "CULTURE_SPORT"
