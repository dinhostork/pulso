"""Seed a grouped discussion directly, for the Perspective reads (#98).

`participate` publishes Opinions with their Positions; `group` stores a
current generation over them, as the refresh would. `contract_scenario`
builds the exact discussion of docs/contracts/opinion-engine (`pulse.json`,
`perspective.json`, `perspective-members.json`) and `rename` turns those
examples into the response expected for the rows it created.
"""

import json
from dataclasses import dataclass, field
from itertools import count
from pathlib import Path
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db.models import Max
from django.utils import timezone

from opinions.models import (
    DiscussionGeneration,
    DiscussionState,
    Opinion,
    OpinionPerspective,
    Perspective,
    PerspectiveLineage,
    PerspectiveRelation,
    Position,
    Reply,
    Representation,
)

CONTRACTS = Path(__file__).resolve().parents[3] / "docs" / "contracts" / "opinion-engine"
_numbers = count(1)


def participate(story, position, size, *, authors=None):
    """`size` participants with a published Opinion under one position."""

    now = timezone.now()
    authors = authors or get_user_model().objects.bulk_create(
        get_user_model()(username=f"participant-{next(_numbers)}", display_name="Ana Luz")
        for _ in range(size)
    )
    Position.objects.bulk_create(
        Position(
            user=author,
            story=story,
            value=position,
            state="ACTIVE",
            declared_at=now,
            changed_at=now,
        )
        for author in authors
    )
    return Opinion.objects.bulk_create(
        Opinion(
            story=story,
            author=author,
            position=position,
            body="An opinion.",
            state="PUBLISHED",
            client_request_id=uuid4(),
            state_changed_at=now,
        )
        for author in authors
    )


def group(story, *groups, links=(), state="CURRENT", lineages=None, terms=("access", "cost")):
    """Make `groups` (lists of Opinions) the Story's current generation.

    Members get descending similarity and the first three are representatives.
    `links` are `(source, target)` group indexes. Returns one lineage per
    group; pass them back as `lineages` to keep them in the next generation.
    """

    now = timezone.now()
    DiscussionGeneration.objects.filter(story=story).update(is_current=False)
    generation = DiscussionGeneration.objects.create(
        story=story,
        input_signature="a" * 64,
        model_key="model-test",
        clustering_key="cluster-test",
        labeler_key="label-test",
        is_current=True,
        generated_at=now,
    )
    lineages = lineages or PerspectiveLineage.objects.bulk_create(
        PerspectiveLineage(story=story, position=members[0].position) for members in groups
    )
    perspectives = Perspective.objects.bulk_create(
        Perspective(
            generation=generation,
            lineage=lineage,
            position=members[0].position,
            label_terms=list(terms),
            member_count=len(members),
        )
        for lineage, members in zip(lineages, groups, strict=True)
    )
    OpinionPerspective.objects.bulk_create(
        OpinionPerspective(
            perspective=perspective,
            generation=generation,
            opinion=opinion,
            opinion_revision=opinion.revision,
            similarity=round(0.99 - index / 1000, 6),
            representative_rank=index + 1 if index < 3 else None,
        )
        for perspective, members in zip(perspectives, groups, strict=True)
        for index, opinion in enumerate(members)
    )
    PerspectiveRelation.objects.bulk_create(
        PerspectiveRelation(
            generation=generation,
            source=perspectives[source],
            target=perspectives[target],
            kind="COUNTERPOINT",
            similarity=0.9,
        )
        for source, target in links
    )
    DiscussionState.objects.update_or_create(
        story=story, defaults={"refresh_state": state, "input_signature": "a" * 64}
    )
    return lineages


@dataclass
class ContractScenario:
    viewer: object  # Author of Opinion 31, the examples' first account
    opinions: dict[str, Opinion]
    names: dict[tuple[str, str], str] = field(default_factory=dict)

    def rename(self, name):
        """The example `name` with the IDs and times of the rows created here."""

        return self._renamed(json.loads((CONTRACTS / f"{name}.json").read_text()))

    def _renamed(self, value, key=""):
        if isinstance(value, dict):
            return {
                name: self._renamed(item, "opinion" if name == "id" and "body" in value else name)
                for name, item in value.items()
            }
        if isinstance(value, list):
            return [self._renamed(item) for item in value]
        return self.names.get((key, value), value) if isinstance(value, str) else value


def contract_scenario(story) -> ContractScenario:
    documents = [
        json.loads((CONTRACTS / f"{name}.json").read_text())
        for name in ("pulse", "perspective-members")
    ]
    examples = {}

    def collect(value):
        for item in value.values() if isinstance(value, dict) else value:
            if isinstance(item, dict | list):
                collect(item)
        if isinstance(value, dict) and "body" in value:
            examples[value["id"]] = value

    for document in documents:
        collect(document)
    opinions = {}
    for example_id, example in sorted(examples.items()):
        author = get_user_model().objects.create_user(
            username=f"example-{example_id}", display_name=example["author"]["display_name"]
        )
        (opinion,) = participate(story, example["position"], 1, authors=[author])
        Opinion.objects.filter(pk=opinion.pk).update(
            body=example["body"], created_at=example["created_at"]
        )
        fans = participate_elsewhere(example["reply_count"] + example["represents_count"])
        Reply.objects.bulk_create(
            Reply(
                opinion=opinion,
                author=fan,
                body="A reply.",
                state="PUBLISHED",
                client_request_id=uuid4(),
                state_changed_at=timezone.now(),
            )
            for fan in fans[: example["reply_count"]]
        )
        Representation.objects.bulk_create(
            Representation(opinion=opinion, user=fan, opinion_revision=1)
            for fan in fans[example["reply_count"] :]
        )
        opinions[example_id] = opinion

    pulse = documents[0]
    groups, items = [], []
    for entry, counted in zip(
        pulse["perspectives"]["by_position"], pulse["distribution"], strict=True
    ):
        shown = [o for o in opinions.values() if o.position == entry["position"]]
        others = participate(story, entry["position"], counted["count"] - len(shown))
        for item in entry["items"]:
            first = [opinions[item["representative"]["id"]]]
            if item["id"] == "301":
                first = [opinions[number] for number in ("31", "32", "33", "34")]
            missing = item["member_count"] - len(first)
            groups.append(first + [others.pop() for _ in range(missing)])
            items.append(item)
    lineages = group(story, *groups, links=[(0, 2), (2, 0)])
    generation = DiscussionGeneration.objects.get(story=story)
    generation.generated_at = pulse["perspectives"]["generated_at"]
    generation.save()
    names = {("story_id", "45"): str(story.pk)}
    for lineage, item in zip(lineages, items, strict=True):
        Perspective.objects.filter(lineage=lineage).update(label_terms=item["label_terms"])
        names["id", item["id"]] = names["perspective_id", item["id"]] = str(lineage.pk)
    for example_id, opinion in opinions.items():
        names["opinion", example_id] = str(opinion.pk)
    return ContractScenario(opinions["31"].author, opinions, names)


def participate_elsewhere(size):
    """Accounts that do not take part in the Story."""

    return get_user_model().objects.bulk_create(
        get_user_model()(username=f"reader-{next(_numbers)}", display_name="Ana Luz")
        for _ in range(size)
    )


def latest_lineage_id() -> int:
    return PerspectiveLineage.objects.aggregate(latest=Max("pk"))["latest"] or 0
