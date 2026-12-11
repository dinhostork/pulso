# ADR 0018: Counterpoint is a derived cross-position relation

## Context
Counterpoint exploration is an MVP experience. ADR-0006 lists COUNTERPOINT as
the first Perspective relation, but the stack has no stance or argument model.
With Perspectives formed within one position, opposing reasoning lives in
other partitions.

## Decision
Each Perspective gets at most one outgoing counterpoint. The target is the
Perspective under another position whose centroid is most similar, above a
calibrated floor. SUPPORT and OPPOSE prefer each other over PARTIAL. PARTIAL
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
- **Forcing a pair for every Perspective:** manufactures false balance.

## Consequences
Counterpoints are as good as the similarity signal and the corpus calibration,
and are reported as synthetic figures. QUALIFICATION and COMPLEMENT relations
remain future work. See the
[Opinion Engine design](../architecture/opinion-engine.md#counterpoints-96).
