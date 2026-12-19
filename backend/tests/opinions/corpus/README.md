# Opinion Engine evaluation corpus

`corpus.json` in this directory is a labelled set of short English Opinions on
four fictional Stories. It is the ground truth that Perspective grouping
(#92), labels and representatives (#95) and counterpoints (#96) are measured
against offline, so their quality is computed in CI and never asserted.

**All figures measured on this corpus are synthetic.** Every Opinion was
written for this repository. It contains no real user text, and the places,
councils and districts are fictional; no real person is named. Scores on this
corpus are never a statement about production accuracy.

## Format

```json
{
  "schema_version": 1,
  "language": "en",
  "stories": [
    {
      "id": "harrow-free-fares",
      "title": "Headline of the Story's single Article",
      "summary": "Body of that Article.",
      "opinions": [
        {
          "id": "fares-01",
          "position": "SUPPORT",
          "group": "fares-sup-traffic",
          "counterpoint_group": "fares-cp-traffic",
          "cases": ["near_duplicate"],
          "body": "The Opinion text, already in its normalized Phase 4 form."
        }
      ]
    }
  ]
}
```

- `id` is stable and never reused. Tests refer to Opinions by it, because
  database primary keys differ between runs.
- `group` is the argument the Opinion makes. Opinions with the same `group`
  belong to one partition (one Story, one position) and should form one
  Perspective. `singleton` means the Opinion makes a point nobody else makes
  and must stay unassigned. A multi-argument Opinion carries its primary
  argument's group.
- `counterpoint_group` says which argument groups, under different positions,
  speak to the same point. Every member of a group shares its value. Singletons
  and UNDECIDED Opinions have none.
- `cases` flags the special records listed below.
- Bodies follow the Phase 4 text rules (1–500 code points, at most 20 line
  breaks) and are stored already normalized, so the exact body is the text the
  engine embeds.
- The schema refuses anything else, so the corpus cannot carry vectors,
  similarities, thresholds or engine output.

## Cases

| Case | Count | Meaning |
| --- | --- | --- |
| `stories` | 4 | Stories, each with 43–46 Opinions across all four positions |
| `opinions` | 180 | Labelled Opinions |
| `paraphrase_groups` | 38 | Argument groups of 3–7 Opinions; every SUPPORT, OPPOSE and PARTIAL partition has at least two |
| `grouped_opinions` | 150 | Opinions that belong to a group |
| `minority_groups` | 28 | Groups of 3 or 4 Opinions, measured by minority retention |
| `small_groups` | 3 | Groups of exactly 3 near-paraphrases in a partition of 3–5 (`fares-und-figures`, `wind-und-report`, `oldtown-und-rarely`, which fills its whole partition of 3) |
| `singletons` | 30 | Opinions that must stay unassigned, off-topic ones included; the Kelden UNDECIDED partition (5 Opinions) has no group at all |
| `counterpoint_groups` | 7 | Shared points across positions: six pair SUPPORT with OPPOSE, six reach PARTIAL, and `oldtown-cp-access` links only OPPOSE and PARTIAL |
| `small_group` | 9 | Opinions in the small groups above |
| `hard_negative` | 6 | Opinions sharing vocabulary with an Opinion of another group in the same partition (for example "the cost to the council is too high" against "the cost of a ticket is not what keeps people off the bus") |
| `multi_argument` | 4 | Opinions making two points, labelled with their primary one |
| `near_duplicate` | 6 | Opinions that differ from another member of their group by a word or two |
| `off_topic` | 5 | Opinions about something other than the Story, all singletons |

`test_corpus_integrity.py` checks this table against the file.

## Recorded vectors

`recorded_local_embeddings.json` is not part of the corpus and holds no ground
truth. It stores one vector per Opinion body from the pinned local model
(`semantic.local_embeddings`, `model_key` recorded in the file), in the format
of `tests.semantic.recorded`, so the evaluation replays the real model with no
network and no optional dependency. Regenerate it after changing any body or
the pinned model, with the weights downloaded:

```bash
uv run --locked --group embeddings python -m tests.opinions.recorded_embeddings
```

`--check` verifies the stored file instead: one finite vector of the stored
dimension per Opinion, reproduced bit-for-bit by the local weights.

## Loading and metrics

`tests/opinions/opinion_corpus.py` reads and validates the corpus, and
`load_corpus` builds it in a test database: accounts with display names, and
every Opinion published through the Phase 4 `publish_opinion` service, so each
one is `PUBLISHED` with an `ACTIVE` Position. Stories, which have no write
service, are created as News rows the way the Phase 4 test factories create
them.

`tests/opinions/opinion_metrics.py` scores a grouping and counterpoint
relations against the labels: pairwise precision and recall within
partitions, singleton retention, small-group recovery, minority retention and
counterpoint precision. Its definitions are in the module docstring.
