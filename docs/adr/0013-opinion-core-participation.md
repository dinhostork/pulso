# ADR 0013: Position follows a published Opinion

## Context
A stance should count at most once per account and Story while the argument,
its edits and moderation state remain auditable.

## Decision
D-1 = A. Publishing an Opinion declares the Position; withdrawing the Opinion
withdraws it. Position is a separate unique row per account/Story with
append-only transition events, and the Opinion carries the position under
which its current argument was written. Replies are flat and never votes.
Account erasure removes owned participation and clears body fields without
discarding other authors' history.

## Alternatives
Independent positions would lower posting friction but allow context-free
votes and independent lifecycles. A position stored only on an Opinion
simplifies the happy path but loses a stable record across republication.

## Consequences
Creation, editing, removal and deletion coordinate both rows in a transaction
with the lock order and transition matrix in the
[Opinion Core contract](../architecture/opinion-core.md#lifecycle-and-database-rules).
