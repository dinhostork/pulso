# ADR 0017: The Pulse is a live count of active Positions

## Context
ADR-0007 requires one active position per user and Story and an aggregate
that can be recomputed from authoritative state. It sketches an asynchronous
recalculation and warns about aggregate drift and small samples. Phase 4 keeps
exactly one Position row per account and Story.

## Decision
Every Pulse read counts the Story's `ACTIVE` Positions grouped by value, with
an index on `(story, state, value)`. There is no aggregate table, counter,
cache or task. Percentages are largest-remainder integers that sum to 100,
shown only from 10 participants. The participant count is always shown
(D-4 = A). Snapshots are left to Phase 7. The Pulse is identical for every
viewer and is not used by Feed ordering.

## Alternatives
- **An asynchronously maintained aggregate (ADR-0007's sketch):** adds drift,
  reconciliation and an eventual-consistency state for a few indexed rows.
- **Percentages at any size:** shows "67%" for 3 people.
- **A higher threshold:** hides most early discussions.

## Consequences
The Pulse is never stale and never needs reconciliation. A counter table
requires a measured budget breach and a new ADR, as in Phase 4. This refines
ADR-0007's recalculation and asynchronous-processing sections. See the
[Opinion Engine design](../architecture/opinion-engine.md#pulse-87).
