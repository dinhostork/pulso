# Ranking evaluation corpus

`corpus.json` in this directory holds fictional English Stories and reader
personas. It is the ground truth that the ranking rule (#135), the area vectors
(#133) and the trained model (#139) are measured against offline.

**All figures measured on this corpus are synthetic.** Every Story was written
for this repository. The countries, companies, hospitals and events are
invented, no person is named, and no persona describes a real reader. A score
here shows how a rule behaves. It never shows that readers are satisfied.

## Format

Stories:

| Field | Meaning |
| --- | --- |
| `id` | Stable identifier, never reused |
| `set` | `CANDIDATE` Stories are ranked. `HISTORY` Stories are older and exist to be signals |
| `title`, `summary` | The text of the Story's single Article |
| `areas` | One or two of the eight areas, primary first |
| `source`, `published_hours_ago` | A fictional publisher, and the age at the time of ranking |
| `cases` | The special cases below. `entity` and `topic` name what a case shares |

Personas:

| Field | Meaning |
| --- | --- |
| `split` | `CALIBRATION` or `HELD_OUT`. **Held-out personas must not be used to choose any weight** |
| `interests` | Ground truth: the areas the persona should find relevant. Never given to a ranker |
| `areas` | Areas chosen in the app |
| `signals` | `SAVED`, `DISCUSSED` or `READ` Stories with their age in days; reads carry their strongest evidence |
| `dismissed`, `exposures` | "Not interested" Stories, and in how many For you sessions a Story was shown |

The schema refuses any other field, so the file cannot carry vectors, scores,
weights, positions or ranker output.

## Cases

| Case | Count | Meaning |
| --- | --- | --- |
| `stories` | 120 | 15 for each area: 4 in the history and 11 candidates |
| `candidates` | 88 | Published 1 to about 131 hours ago |
| `history` | 32 | Published 6 to 68 days ago |
| `same_entity` | 15 | The same country, company or hospital in Stories of different areas |
| `border_area` | 15 | Stories with two valid areas |
| `near_duplicate` | 8 | Pairs about one topic that are different events |
| `misleading_words` | 7 | Stories that borrow the vocabulary of another area, such as a "price war" |
| `personas` | 8 | One interest, two, three, areas only, no signals, and many dismissals |
| `held_out` | 4 | Personas reserved for the final figures |

`gadget-reader` also saved a candidate. A ranker must not lift that Story
because it resembles itself; #135 tests it.

## Baselines

Precision at 10, and the coverage of interests in the first 20 Stories for the
single mean vector. `newcomer` has no interests, so it has no precision. Stories
a persona already signalled are left out before scoring.

| Persona | Split | Latest | Random | Single mean | Coverage, single mean |
| --- | --- | --- | --- | --- | --- |
| `gadget-reader` | calibration | 0.10 | 0.15 | 0.80 | 1.00 |
| `ward-and-front` | calibration | 0.40 | 0.30 | 1.00 | 1.00 |
| `quiet-chooser` | calibration | 0.10 | 0.28 | 0.10 | 1.00 |
| `field-naturalist` | held-out | 0.30 | 0.15 | 0.80 | 1.00 |
| `courts-and-cinema` | held-out | 0.20 | 0.25 | 0.50 | 1.00 |
| `civic-generalist` | held-out | 0.20 | 0.44 | 1.00 | 1.00 |
| `war-weary` | held-out | 0.40 | 0.30 | 0.80 | 1.00 |

How to read them:

- Texts, labels and publication times were fixed before any vector was
  computed, and were not changed afterwards.
- Random is the mean of 200 seeded orders, so it is close to the share of
  relevant candidates. The fixed publication times put Latest below it for four
  personas. Beating Latest alone therefore proves little.
- `quiet-chooser` only chose areas. The single mean vector does not use them, so
  it falls back to Latest. With the area vectors below its precision is 1.00.
- With 11 candidates in each area, coverage at 20 is already complete and does
  not separate rankers. Precision and concentration do.
- Four held-out personas catch gross errors. They do not measure quality.

`test_ranking_corpus.py` checks the counts and the figures against the files.

## Ranking rule

Precision at 10 of the rule of #135, next to the baselines. *Affinity* is the
order of the rule's score before the mix: it shows what the rule believes about
interest, so it is the column to compare with the single mean vector. *Affinity,
raw* is the same without subtracting the mean candidate and without a minimum
similarity (#160). *Page* is what a reader
gets, as the mean of 30 refreshes. Only 6 of its first 10 places are chosen by
affinity, so it cannot come close to 1.

| Persona | Split | Latest | Random | Single mean | Affinity, raw | Affinity | Page |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `gadget-reader` | calibration | 0.10 | 0.15 | 0.80 | 0.70 | 0.70 | 0.50 |
| `ward-and-front` | calibration | 0.40 | 0.30 | 1.00 | 1.00 | 1.00 | 0.70 |
| `quiet-chooser` | calibration | 0.10 | 0.28 | 0.10 | 1.00 | 1.00 | 0.61 |
| **Mean** | calibration | 0.20 | 0.24 | 0.63 | 0.90 | 0.90 | 0.61 |
| `field-naturalist` | held-out | 0.30 | 0.15 | 0.80 | 0.60 | 0.80 | 0.50 |
| `courts-and-cinema` | held-out | 0.20 | 0.25 | 0.50 | 0.40 | 0.90 | 0.62 |
| `civic-generalist` | held-out | 0.20 | 0.44 | 1.00 | 0.90 | 1.00 | 0.72 |
| `war-weary` | held-out | 0.40 | 0.30 | 0.80 | 1.00 | 1.00 | 0.71 |
| **Mean** | held-out | 0.28 | 0.29 | 0.78 | 0.72 | 0.93 | 0.64 |

- On both splits the affinity order beats the three baselines on average, and
  centring beats raw similarities when neither has a minimum. The page beats Latest and random, and no
  persona gets a worse page than Latest.
- The rule is not better for everyone: `gadget-reader` is served better by a
  single mean vector, 0.80 against 0.70. It has one interest, where one mean is
  enough.
- The page is less precise than the single mean vector for most personas. That
  is the price of 4 recent and 4 exploration cards in every 20.
- In 100 refreshes of each persona, every interest of a reader appears in the
  first 20 cards and no area takes more than 60% of them.

**One rule was added after looking at held-out personas.** Weights and half-lives
follow the issue or the calibration personas. Without a minimum for each
interest, `civic-generalist` (held-out, three interests) saw all three in only
43 of 200 refreshes; no calibration persona has three. The minimum of two
affinity cards for each interest in a block fixes that, so the held-out result
for this one criterion is not independent evidence. Precision did not decide
the number. On the real Stories of #142 this persona saw all three interests in
the first 20 cards, in the one order that was looked at; a new corpus should
still confirm it.

**The model of #139 gives the same figures**, to two decimals, for every
persona: its one learned weight, 0.91 for reads against 1 for saves and
discussions, reorders too little to matter here. The personas, held-out ones
included, were also used to decide that the model must not score recency, so
they are no longer independent for that.

## Reasons (#160)

Of the cards that name a signal, how many are about it: the chosen area, or an
area of the one saved Story. Each area row is a reader who only chose that area.
The last row adds up 32 readers who each saved one Story of the history.

| Signal | First 20 cards | First 60 cards |
| --- | --- | --- |
| `WORLD_POLITICS` | 11 of 11 | 11 of 11 |
| `WAR_CONFLICT` | 11 of 11 | 11 of 11 |
| `CRIME_JUSTICE` | 10 of 10 | 10 of 10 |
| `BUSINESS_ECONOMY` | 8 of 8 | 8 of 8 |
| `TECHNOLOGY` | 9 of 10 | 9 of 10 |
| `SCIENCE_ENVIRONMENT` | 8 of 8 | 8 of 8 |
| `HEALTH` | 11 of 11 | 11 of 11 |
| `CULTURE_SPORT` | 10 of 10 | 10 of 10 |
| **All areas** | 78 of 79 | 78 of 79 |
| One saved Story | 163 of 211 | 163 of 211 |

Before the minimum similarity, at commit `7c5be9a`, all areas had 80 of 96 and
95 of 267, and one saved Story had 227 of 384 and 343 of 1,111.

- The cost is fewer explained cards, right ones included. In the affinity order
  `gadget-reader` went from 0.80 to 0.70 and `courts-and-cinema` from 1.00 to
  0.90, while `field-naturalist` went from 0.70 to 0.80. No page got less
  precise, and `war-weary` went from 0.61 to 0.71.
- **These figures are not independent.** The two minimums were chosen on these
  Stories, held-out personas included, and on 176 real ones.
- Sharing an area is a rough stand-in for "similar to a Story you saved".

`test_ranking_quality.py` checks the figures of this section and of the previous
one for the rule and for the model, which are the same.

## Interest areas

How well the reference vectors of #133 place all 120 Stories, centred on the
mean of the candidates. A Story is right when its nearest area is one of its
labels. The columns after the accuracy count where the 15 Stories with that
primary area went, in the same order as the rows.

| Primary area | Accuracy | Politics | War | Crime | Business | Technology | Science | Health | Culture |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `WORLD_POLITICS` | 1.00 | 15 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `WAR_CONFLICT` | 1.00 | 0 | 15 | 0 | 0 | 0 | 0 | 0 | 0 |
| `CRIME_JUSTICE` | 0.93 | 0 | 0 | 14 | 0 | 1 | 0 | 0 | 0 |
| `BUSINESS_ECONOMY` | 1.00 | 0 | 0 | 0 | 15 | 0 | 0 | 0 | 0 |
| `TECHNOLOGY` | 1.00 | 0 | 0 | 0 | 0 | 14 | 0 | 1 | 0 |
| `SCIENCE_ENVIRONMENT` | 0.93 | 0 | 0 | 0 | 1 | 0 | 14 | 0 | 0 |
| `HEALTH` | 1.00 | 0 | 0 | 0 | 1 | 0 | 0 | 14 | 0 |
| `CULTURE_SPORT` | 0.93 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 14 |

The margin is the distance between the two highest similarities:

| Nearest area | Stories | 10% | Median | 90% |
| --- | --- | --- | --- | --- |
| Right | 117 | 0.078 | 0.176 | 0.298 |
| Wrong | 3 | 0.007 | 0.013 | 0.038 |

- The phrases were written before any of these figures was computed and were not
  changed afterwards. They were still written by someone who knew the corpus.
- 117 of 120 are right. The three errors are `orvane-data-search`,
  `air-quality-city` and `street-art-festival`, all with a small margin.
- Comparing with the two closest phrases of each area, instead of their mean,
  placed all 120. Three Stories are too few to justify 40 vectors instead of 8.
- Real news is harder. On 176 real Stories, labelled by hand, one phrase for each
  area placed 82%. Several phrases were not measured there. The review of #142
  found areas explaining unrelated Stories when there is little news about them
  ([#160](https://github.com/dinhostork/pulso/issues/160)).

`test_area_vectors.py` checks these figures.

## Recorded vectors

`recorded_local_embeddings.json` holds one vector for each Story, from the
pinned local model, keyed by the hash of the exact text News would embed. CI
replays it without a model or a network, and fails if the texts and the vectors
do not match. Regenerate it after changing a text or the model:

```bash
uv run --locked --group embeddings python -m tests.recommendation.recorded_embeddings
```

`--check` compares the stored file with the local weights and allows a small
tolerance, because the quantized model is not bit-stable across environments.

## Modules

In `recommendation/evaluation/`, because `recommendation_compare` needs them in a
deployment without the tests:

- `ranking_corpus.py` reads and validates the file.
- `personas.py` turns a persona into signals, with the recorded vectors.
- `comparison.py` ranks local Stories for a persona.

In `backend/tests/recommendation/`:

- `recorded_embeddings.py` records the vectors again.
- `ranking_metrics.py` holds the pure metrics, defined in its docstring.
- `area_evaluation.py` measures the interest areas.
- `rule_evaluation.py` runs the ranking rule on the personas.
- `ranking_baselines.py` holds the three baselines and the failure report, which
  prints the persona and its first ten titles.
