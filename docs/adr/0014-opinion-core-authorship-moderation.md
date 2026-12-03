# ADR 0014: Public display names and reversible moderation

## Context
The login name is private. A reader needs to recognize authors without
learning account identifiers, and operators need to handle complaints without
making the reporter or removed content public.

## Decision
D-2 = A. Accounts owns a user-chosen, non-unique display name, independently
of the login name. Opinions owns reports, reversible removal, restoration and
audit records. Account deletion is a coordinated, terminal erase operation;
published replies by others may retain an anonymous tombstone anchor.

## Alternatives
Reusing usernames would expose login identifiers. Per-story pseudonyms reduce
cross-story linkability but increase complexity and hamper continuity.
Operator-assigned names require a manual gate for every new author.
Immediate hard deletion would destroy other participants' conversation context.

## Consequences
No public username, ID or reporter identity. Reports are private; snapshots
expire on resolution. The public discussion never exposes a removed body.
See [visibility and moderation](../architecture/opinion-core.md).
