# ADR 0020: The For you order is a fixed mix, frozen when the reader refreshes

## Context
A feed that shows only the closest matches narrows quickly, and one that scores
every page again repeats and skips cards while the reader scrolls. Latest pages
by creation time and the app accepts only that ordering on `/api/feed`. Two
local measurements informed the rule, both on 176 collected Stories with labels
made by hand: a single mean vector lost quality for readers with several
interests, and subtracting the mean of the candidates made similarities more
useful.

## Decision
**Candidates** are the 300 most recent feed-eligible Stories. **Affinity** to a
kind of signal is the mean of the two highest similarities between the Story
and the reader's signals of that kind, after subtracting the mean vector of the
candidates. Below 30 candidates nothing is subtracted. Vectors are compared
only within one `model_key`. **Recency** uses the latest publication time,
never later than now, and falls back to the creation time.

**Mix:** each block of 20 cards holds 12 chosen by affinity, 4 by recency and 4
for exploration, at fixed interleaved places. Exploration comes from areas the
reader did not choose and that are far from their signals. A shortage in one
group is filled by the others and reported. At most two consecutive cards share
the same nearest area or the same single source, unless nothing else is
available.

**Limits inside a block (added with #135):** one nearest area holds at most 12
of the 20 cards, which keeps the 60% limit even when recent Stories share the
area the reader follows. Each interest gets at least two affinity cards, or
fewer when there are more than six interests, so a strong interest cannot hide
the others. The area limit wins over the mix, and the mix wins over the limit
on consecutive cards.

**A reason needs a match (added with #160).** A chosen area explains a Story only
when it is the area nearest to it and the similarity is at least 0.10. A saved,
discussed or read Story needs 0.15. Anything else takes no affinity place, so 12
is the most a block can hold, not a promise; recent Stories fill the rest.

**The model scores the affinity cards; it cannot change the mix.** A
deterministic rule with the same inputs is the baseline and the fallback. Every
parameter is part of a versioned `ranking_key`.

**Order:** For you has its own endpoint and the ordering name `for_you_v1`. The
first page freezes up to 200 Story IDs and their reasons in a signed cursor
bound to the account. Later pages follow it and only drop Stories that became
unavailable or were dismissed. With no signals the order is exactly Latest and
the page says it is not personalized.

Each card carries at most one reason. The nearest area is an internal estimate
and is never shown as a fact about the Story; the only area on the wire is one
the reader chose.

## Alternatives
- **One list ordered by score:** the simplest, but nothing guarantees recent or
  unfamiliar Stories.
- **A single mean vector per reader:** mixes unrelated interests. The rule is
  compared with it on the affinity order, before the mix, because a page that
  reserves 8 of 20 places for other cards cannot match a list of closest
  matches.
- **No minimum for each interest:** a synthetic reader with three interests saw
  all of them in the first 20 cards in 43 of 200 refreshes. That persona was
  held out, so the corpus cannot confirm the minimum independently.
- **One minimum similarity for areas, without the nearest area:** at 0.15 it was
  right less often (0.90 against 0.99 on the corpus, 0.85 against 0.89 on 176
  real Stories).
- **An affinity card without a reason:** installed apps refuse a personalized page
  with a card that has none.
- **Scoring each page:** needs no long cursor, but repeats and skips cards.
- **Storing the frozen order in the database:** a write in a GET, and one more
  record of behaviour to erase.
- **Reordering `/api/feed`:** breaks installed apps and hides which order is
  active.
- **Popularity as a feature:** starts the feedback loop described in ADR-0008.

## Consequences
Exploration has a guaranteed share, at the cost of some relevance. A reader whose
area has little news gets a page close to Latest, and "Recent" further down can
mean a few days old when little was published. New Stories
appear only after a refresh, and a chain ends after 200 cards. The cursor is
signed, not encrypted: it shows readers their own order and reasons, so request
logs must not keep the query string. The number of sources is not used as a
quality score, because it does not mean independent verification.

## Revisit when
- readers or an evaluation show that the 12/4/4 mix is wrong;
- 300 candidates no longer cover the last few days of Stories;
- the cursor approaches its 4,096-character limit;
- the embedding model changes, which requires a new `ranking_key` and a new
  evaluation.

See the [Recommendation design](../architecture/recommendation.md).
