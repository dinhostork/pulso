# ADR 0019: Recommendation uses bounded, private signals of interest

## Context
ADR-0008 lets Recommendation choose which Stories a reader sees and in what
order, and lists possible signals without fixing them. ADR-0011 and ADR-0012
require an explicit contract before Recommendation reads Reading data. The
Opinion Engine hands over one fact only: that a reader took part in a Story's
discussion. What a person reads can reveal political or health interests, so
the limits must exist before the first row is stored.

## Decision
**Allowed signals:** the areas a reader chooses, saved Stories, the Stories
whose discussion they joined, "Not interested", bounded reading events, and
qualified exposure of For you cards.

**Never a signal:** the value of a position, Opinion text, replies, Represents
me, Perspectives, the Pulse, and any popularity count. Opinions exposes only
Story IDs and the time of the first declaration (`declared_at`), so changing a
position cannot change a feed. This is stricter than ADR-0008, which allowed a
position as contextual information.

**Reading events** record that a Story was opened, how long it was read in one
of four ranges, and that a source was opened. They hold no exact seconds, URL,
text, device or location. Reading owns the rows. They are separate from
`FeedImpression`, whose meaning under ADR-0012 does not change: ADR-0012
prevails over the conceptual `duration`, `opened` and `interacted` fields drawn
in ADR-0008. For you exposures use a new surface, `FOR_YOU_FEED`. `HOME_FEED`
exposures never influence ranking.

**Notice first:** collection is on by default, but the server accepts no
reading event and serves no For you page until the reader has seen the current
notice. This includes signals that existed earlier, such as bookmarks. A change
in what is stored needs a new notice version, shown again before collection
continues.

**Pause and reset are different actions.** Pausing stops collecting reading
events and stops using every signal; stored reading events still expire after
30 days and the profile is deleted after 30 days of pause. Reset deletes
areas, "Not interested" choices, the profile, all reading events and all For
you exposures at once, and earlier bookmarks and discussions stop counting. It
keeps the bookmarks and Opinions themselves, the paused state and the record
that the notice was seen. `HOME_FEED` exposures are not touched, because they
never influence ranking.

**The profile is stored and derived.** It references Stories and areas and
never copies vectors. Every read checks it against the current signals, so an
undone signal stops counting on the next refresh. It is rebuilt at least daily,
so an expired event stops counting too. A profile that nothing rebuilt for 30
days is deleted (added with #138): an account that never saw a newer notice is
not paused, but its profile would outlive the events behind it.

Raw reading events and impressions are deleted automatically after 30 days,
and "Not interested" choices after 90. Deleting an account deletes all of
these rows in the same transaction.

## Alternatives
- **Only explicit actions (saves, discussions, areas):** collects less, but says
  little about readers who never save or write.
- **Opt-in reading events:** the safer default for privacy. Rejected as a product
  decision; the notice, the ranges, 30 days, pause and reset limit the cost.
- **Extending `FeedImpression`:** would change the meaning of rows already stored.
- **No stored profile, computed per request:** simpler to erase. A stored one was
  chosen, with the signature check and daily rebuild to keep it honest.
- **Deleting everything on pause:** removes the choice to come back; reset covers
  it on the same screen.
- **Using the position value:** builds the confirmation filter ADR-0008 warns about.

## Consequences
Readers get a feed that reflects what they read, and Pulso holds up to 30 days
of reading history per account. The interface must say that pausing does not
delete. Events are client reports and can be forged; they never support a claim
about attention.

An interest in politics or health may be sensitive personal data. **The legal
basis for collection by default must be reviewed before real readers use
Pulso.** This ADR is not that review.

## Revisit when
- the legal review asks for consent before collection, or real readers are
  invited;
- a new kind of event, a longer retention or data sharing is proposed;
- the 30-day window proves too short or longer than ranking needs;
- Pulso data is considered for training (see
  [ADR-0021](0021-ranking-model-and-training-data.md)).

See the [Recommendation design](../architecture/recommendation.md).
