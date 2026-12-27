# ADR 0022: Engagement is a habit with an end

## Context
Phase 7 redesigns the app, and the product wants people to enjoy it and come back.
Many ways to bring people back work by removing stopping points, creating urgency
or rewarding time. ADR-0008 already rejects ranking by engagement alone, because it
can favor outrage, repetition and polarization. The same risk exists in the
interface, which ADR-0008 does not cover.

Regulators are also looking at these patterns. In February 2026 the European
Commission [preliminarily found](https://digital-strategy.ec.europa.eu/en/news/commission-preliminarily-finds-tiktoks-addictive-design-breach-digital-services-act)
that endless scroll, autoplay, push notifications and a highly personalized
recommender in TikTok breach the Digital Services Act. In Brazil, press coverage of
the rules for minors (Law 15.211/2025) describes limits on endless scroll and
autoplay. We did not check the official text of the Brazilian rules.

## Decision
Pulso aims for a habit with an end: people return because the visit was worth it,
finish, and leave.

**What the interface uses:**
- a position chosen before the result, always optional;
- the reader's own place in the Pulse, visible only to them;
- the counterpoint one tap away;
- a return signal only when there is new reporting;
- a selection that ends and says so;
- a reason on each For you card, and "Not interested" with Undo.

**What the interface refuses:**
- endless scroll, or content that loads after the stated end;
- autoplay;
- streaks, points, badges or any reward for time or frequency;
- urgency or guilt in copy, and notifications with emotional appeal;
- participation, Opinion or popularity numbers in the Feed;
- a position presented as winning;
- a design that makes the choice better for Pulso easier to find than the other.

**Choosing a position first** happens only when the reader has no position on the
Story. "Show the Pulse" is always visible, nothing is preselected, and nothing is
published, sent or stored by choosing. A position is never used for ranking
(ADR-0019).

**Time in the app is not a goal or a success measure.** This phase adds no metric.
A later phase that wants to measure these effects needs its own decision on data
and legal basis.

## Alternatives
- **Maximize time and frequency** with endless scroll, streaks and notifications:
  likely to raise short-term use, and in conflict with ADR-0008 and with the
  promise that popularity never orders the feed.
- **Show the Pulse first and ask later:** one tap less, but others' answers can
  influence the reader. In a field experiment with comment ratings, an earlier
  positive vote raised the chance of another positive vote by about 32%
  ([Muchnik, Aral and Taylor, 2013](https://pubmed.ncbi.nlm.nih.gov/23929980/)).
- **Require a position to see the Pulse:** would produce answers given only to pass,
  and would distort a count that ADR-0007 keeps honest.
- **No engagement design at all:** leaves the end of the feed, the return to a saved
  Story and the reader's own position without an answer.

## Consequences
Short-term use may be lower than with the refused patterns. Readers who only want to
look at the Pulse pay one extra tap per Story.

The expected effects are hypotheses. The cited study measured votes on comments, not
positions on news, and no Pulso reader has tested the screens. This ADR is a product
decision, not legal advice.

The Pulse counts keep the meaning of ADR-0007: a chosen position counts only after
the Opinion is published.

## Revisit when
- notifications, search or a new way to return to the app is proposed;
- a study with readers contradicts the hypotheses, or shows that the question before
  the Pulse gets in the way;
- the app opens to the public, or to minors, and the applicable rules are reviewed.

See [ADR-0007](0007-pulse-counts-unique-users.md),
[ADR-0008](0008-recommend-stories-not-truth.md),
[ADR-0019](0019-recommendation-signals-and-privacy.md) and the
[approved screens](../ux/phase-7/README.md).
