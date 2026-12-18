# ADR 0016: Perspectives are rebuildable, Story-scoped generations

## Context
ADR-0006 makes Perspectives derived and recalculable but leaves the grouping,
identity, thresholds, text and erasure rules open. Opinions on one Story share
its topic, short texts separate stance poorly, and a derived row must never
keep erased content alive.

## Decision
A worker rebuilds a Story's Perspectives as one generation from its
`PUBLISHED` Opinions, partitioned by position (D-3 = A). Replies are never
inputs. A signature over the eligible `(opinion, revision, position)` set and
the model, grouping and labelling keys guards a compare-and-swap. The
DiscussionState row serializes every derived write of the Story.

A group needs at least 3 eligible Opinions (D-4 = A). Smaller groups leave
their Opinions unassigned but reachable. A group keeps a previous Perspective's
public lineage ID when their members overlap with Jaccard ≥ 0.5; otherwise the
old ID answers `perspective_changed` (D-5 = A).

Perspectives carry no generated prose (D-2 = A): 2–4 system key terms that
each appear in at least 2 members, plus up to 3 representatives chosen by
semantic centrality. Represents me plays no role (D-6 = A). Grouping is
English-only with the pinned local model (D-7 = A). Embeddings live in their
own table keyed by Opinion and model, never on the Opinion row.

Author deletion and account erasure delete the Opinion's embedding and
memberships in the same transaction. Public reads count only memberships whose
Opinion is still `PUBLISHED` at the same revision.

## Alternatives
- **Grouping across positions:** puts "this cuts costs" and "this will not cut
  costs" together.
- **Incremental nearest-group assignment:** order-dependent and never
  reconsiders a merge.
- **Per-generation IDs:** breaks every link on each new Opinion.
- **Generated titles from a local or hosted model:** adds hallucination risk;
  a hosted one also breaks the free-first rule and sends erasable user text to
  a third party.
- **Ranking representatives by marks:** contradicts ADR-0015 and rewards early
  popularity.
- **A multilingual model now:** a second model and corpus. It stays a
  `model_key` change plus a reprocess later.

## Consequences
Perspectives may reshape between visits; the lineage and the `UPDATING` state
make that visible rather than hidden. Early discussions show counts and
individual Opinions only. Non-English Opinions mostly stay unassigned. Changing
a parameter rebuilds every discussion without a migration. See the
[Opinion Engine design](../architecture/opinion-engine.md).
