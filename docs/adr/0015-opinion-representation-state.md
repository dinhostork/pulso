# ADR 0015: Represents me is a revision-scoped mark

## Context
An argument can represent someone without that person adopting the author's
position. An edited argument may no longer express the same view.

## Decision
One mark per viewer and Opinion records the represented revision. No marks on
the viewer's own Opinion or on replies. Repeat PUT preserves the existing
mark; to endorse an edit the viewer removes it and adds it again. The public count is the number of mark rows; each viewer alone can see
whether their mark predates the current revision. No identity list is exposed. Marking does not change participation, sorting or Pulse.

## Alternatives
A generic like would conflate agreement with popularity. Copying marks across
edits preserves counts but misrepresents what the viewer endorsed. An
append-only reaction stream is unnecessary for current-state reads.

## Consequences
The viewer DTO can expose a stale mark separately from the shared count;
removing a mark remains available when the Story is archived.
