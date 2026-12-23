# ADR 0018: Counterpoint is a derived cross-position relation

## Context
Counterpoint exploration is an MVP experience. ADR-0006 lists COUNTERPOINT as
the first Perspective relation, but the stack has no stance or argument model.
With Perspectives formed within one position, opposing reasoning lives in
other partitions.

## Decision
Each Perspective gets at most one outgoing counterpoint. The target is the
Perspective under another position whose centroid is most similar, above a
calibrated floor, and the choice must be mutual: each is the other's best
target (amended in #96). SUPPORT and OPPOSE prefer each other over PARTIAL. PARTIAL
links to SUPPORT or OPPOSE. UNDECIDED neither gives nor receives counterpoints.
The relation is stored per generation and shown in both directions.

The interface claims only "a view on the same point from people who hold
another position". It never claims a rebuttal or correctness. When nothing
qualifies, no counterpoint is shown.

## Alternatives
- **No counterpoints in this phase:** postpones an MVP experience and the
  "disagreement stays discoverable" principle.
- **Stance detection or generated rebuttals:** unavailable without a hosted or
  heavy model, and they would claim more than the system knows.
- **Letting each Perspective take its best target, mutual or not** (the original
  decision): on the evaluation corpus similarity alone barely separates true
  pairs from false ones. It gives 7 correct links out of 9 at the chosen floor,
  and stays free of errors only from 0.8646, 0.0003 above the closest false pair.
- **Forcing a pair for every Perspective:** manufactures false balance.

## Consequences
Counterpoints are as good as the similarity signal and the corpus calibration.
At the chosen floor (0.84) the mutual rule gives 6 links between the labelled
corpus groups, all correct (precision 1.000, recall 0.300). These figures are
synthetic and rest on three pairs. The Perspectives the engine itself forms on
that corpus get no counterpoint, so readers should expect most Perspectives to
have none.

Links come in pairs, so a Perspective's counterpoint also lists it as an
incoming one. QUALIFICATION and COMPLEMENT relations
remain future work. See the
[Opinion Engine design](../architecture/opinion-engine.md#counterpoints-96).
