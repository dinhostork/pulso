"""Explain one Story's discussion from recorded state (#97)."""

import json

from django.core.management.base import BaseCommand, CommandError

from opinions.application.discussion_inspection import explain_discussion

from ._operator import resolve_story, shown, stamp


class Command(BaseCommand):
    help = (
        "Show a Story's refresh state, current generation and Perspective counts. "
        "--show-content adds labels and members' text to stdout."
    )

    def add_arguments(self, parser):
        parser.add_argument("--story", required=True, help="Story id.")
        parser.add_argument("--show-content", action="store_true")
        parser.add_argument(
            "--members", type=int, default=10, help="Members per Perspective with --show-content."
        )

    def handle(self, *args, **options):
        if not 1 <= options["members"] <= 100:
            raise CommandError("--members must be between 1 and 100.")
        explanation = explain_discussion(
            resolve_story(options["story"]),
            show_content=options["show_content"],
            member_limit=options["members"],
        )
        self._state(explanation)
        self._generation(explanation)
        for item in explanation.positions:
            self.stdout.write(
                f"position={item.position} eligible={item.eligible} "
                f"perspectives={item.perspectives} unassigned={item.unassigned}"
            )
        for item in explanation.perspectives:
            self._perspective(item)

    def _state(self, explanation):
        state = explanation.state
        prefix = f"story_id={explanation.story_id} story_status={explanation.story_status}"
        if state is None:
            self.stdout.write(f"{prefix} refresh_state=MISSING")
            return
        self.stdout.write(
            f"{prefix} refresh_state={state.refresh_state} attempts={state.attempts} "
            f"refresh_error={shown(state.refresh_error)} "
            f"refreshed_at={stamp(state.refreshed_at)} updated_at={stamp(state.updated_at)}"
        )
        self.stdout.write(f"input_signature={shown(state.input_signature)}")

    def _generation(self, explanation):
        generation = explanation.generation
        superseded = explanation.superseded_generations
        if generation is None:
            self.stdout.write(f"generation=none superseded_generations={superseded}")
            return
        configured = "unknown" if generation.configured is None else shown(generation.configured)
        retired = generation.retired_lineage_ids
        self.stdout.write(
            f"generation={generation.generation_id} "
            f"generated_at={stamp(generation.generated_at)} "
            f"matches_opinions={shown(generation.matches_opinions)} "
            f"configured_keys={configured} superseded_generations={superseded}"
        )
        self.stdout.write(f"generation_signature={generation.input_signature}")
        self.stdout.write(f"model_key={generation.keys.model_key}")
        self.stdout.write(f"clustering_key={generation.keys.clustering_key}")
        self.stdout.write(f"labeler_key={generation.keys.labeler_key}")
        self.stdout.write(
            f"retired_lineages={len(retired)} "
            f"retired_lineage_ids={shown(','.join(map(str, retired)))}"
        )

    def _perspective(self, item):
        self.stdout.write(
            f"perspective={item.lineage_id} position={item.position} "
            f"members={item.eligible_members} built_members={item.built_members} "
            f"visible={shown(item.visible)} counterpoint={shown(item.counterpoint_id)}"
        )
        if item.label_terms is not None:
            self.stdout.write(f"  label_terms={json.dumps(item.label_terms, ensure_ascii=False)}")
        for member in item.members:
            # JSON keeps a body with line breaks on its own line.
            self.stdout.write(
                f"  opinion_id={member.opinion_id} similarity={member.similarity:.6f} "
                f"representative_rank={shown(member.representative_rank)} "
                f"body={json.dumps(member.body, ensure_ascii=False)}"
            )
