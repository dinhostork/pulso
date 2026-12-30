# Pulso UX

This directory documents the main user experience, navigation model and early wireframes for Pulso.

The wireframes are intentionally low-fidelity. Their purpose is to validate product structure, information hierarchy and interaction flows before visual design and implementation.

> Pulso is not designed as a news feed with a traditional comment section.
>
> The experience moves from a multi-source `Story` to a structured view of public discussion through positions, Perspectives, arguments and counterpoints.

---

## Experience model

The primary content unit in Pulso is a `Story`.

A Story represents an event consolidated from one or more source Articles.

The main experience connects two layers:

```text
NEWS
Story
Facts
Context
Sources

        ↓

PUBLIC DISCUSSION
Pulse
Perspectives
Arguments
Counterpoints
Opinions
```

The factual layer comes first.

Community discussion is presented as a separate layer derived from user participation.

This distinction is reflected throughout the interface.

Related architectural decisions:

- [ADR-0003 — Article != Story](../adr/0003-article-not-equal-story.md)
- [ADR-0004 — AI Is Not a Source of Truth](../adr/0004-ai-is-not-a-source.md)
- [ADR-0006 — Opinion != Perspective](../adr/0006-opinion-not-equal-perspective.md)
- [ADR-0007 — Pulse Counts Unique Users](../adr/0007-pulse-counts-unique-users.md)
- [ADR-0008 — Recommendation Personalizes Discovery, Not Truth](../adr/0008-recommend-stories-not-truth.md)
- [Mobile Feed architecture and contract](../architecture/mobile-feed.md)

## Phase 3 support boundary

The wireframes below preserve the broader product vision; they are not a list
of controls to fake in Phase 3. Mobile Feed supports authenticated Feed and
Saved navigation, Story detail, source lists, external publisher navigation,
bookmark/save/remove, loading/empty/error/preparing/updating/unavailable
states, pull-to-refresh and bounded pagination. Feed order is the same factual
order for every account in this phase.

Phase 3 omits Pulse percentages and participant counts, Opinion and
`Represents me` actions, Perspectives/counterpoints, search/Explore/Profile
tabs, sharing, media/images/source logos, audio, event timelines, “key points,”
and invented “why it matters” content. Empty placeholders for these later
features must not ship. The supported detail label is “Context”; synthesis and
publication/first-seen times remain explicitly distinct.

### Phase 3 route and state map

Issue #46 fixed the navigation shell and #48–#51 implemented every route
below; the [Phase 3 acceptance record](../acceptance/phase-3-mobile-feed.md)
states which behavior was verified natively.

```mermaid
flowchart LR
    SignIn["Sign in"] -->|authenticated| Tabs
    subgraph Tabs["Tabs (only two)"]
        Feed["Feed /"]
        Saved["Saved /saved"]
    end
    Feed --> Story["Story /stories/{id}"]
    Saved --> Story
    Story --> Sources["Sources /stories/{id}/sources"]
    Sources -->|OS browser| Publisher["Publisher page"]
    Story -. back .-> Feed
    Sources -. back .-> Story
```

| Screen  | States (owning issue)                                                                     |
| ------- | ----------------------------------------------------------------------------------------- |
| Feed    | loading, first-load error, refresh error, empty, page-footer error, restart after cap (#48) |
| Story   | loading, error, current, updating, preparing, unavailable, invalid link (#49; invalid link #46) |
| Sources | loading, error, page, context changed, link unavailable (#49)                             |
| Saved   | loading, empty (also after removing the last row), first-load error, refresh error, page-footer error, expired list, normal, preparing/updating, unavailable tombstone with remove (#50) |
| Bookmark action (Feed, Story, Saved) | save/remove, busy while a write for that Story is pending, not saved/removed with retry, unconfirmed with retry of the same action, unavailable/not found (#50) |
| Any     | signed out → sign-in with validated return; unknown path → not found (#45/#46)            |

A cold deep link to a Story or its sources, including one resumed after
sign-in, has Feed beneath it, so back returns to Feed. Opening a publisher
leaves the in-app route unchanged. See the
[mobile README](../../mobile/README.md#navigation-and-reading-ui) for Android
back, iOS stack behavior and the component conventions.

Source count means distinct publisher identities in the stated scope. It does
not mean independent verification. A one-source Story is valid, and missing
byline, publication time, Topic, Summary or Context has an explicit absence
state rather than fabricated copy.

---

## Main navigation

The central exploration flow is:

```mermaid
flowchart LR
    Feed["Feed"]
    Story["Story"]
    Pulse["The Pulse"]
    Perspective["Perspective"]
    Counterpoint["Counterpoint"]
    Opinions["Individual Opinions"]

    Feed --> Story
    Story --> Pulse
    Pulse --> Perspective
    Perspective --> Counterpoint
    Perspective --> Opinions
    Counterpoint --> Perspective
```

Opinion publication forms a parallel flow:

```mermaid
flowchart LR
    Story["Story"]
    Opinion["Give my Opinion"]
    Position["Select Position"]
    Argument["Write Argument"]
    Publish["Publish"]
    Processing["Opinion Processing"]
    Perspective["Perspective"]

    Story --> Opinion
    Opinion --> Position
    Position --> Argument
    Argument --> Publish
    Publish --> Processing
    Processing --> Perspective
```

The UI does not require Perspective processing to finish before the user's Opinion is considered published.

---

# Wireframes

## 1. Feed

![Feed wireframe](wireframes/01-feed.png)

### Purpose

Allow the user to quickly understand an event while making it clear that the Story:

- represents an event rather than a single publication;
- is supported by multiple sources;
- has an associated structured public discussion;
- can be explored in more detail;
- accepts user participation.

### Information hierarchy

The Story card should prioritize:

1. topic and recency;
2. Story title;
3. what happened;
4. why it matters;
5. source count and access to sources;
6. compact Pulse preview;
7. actions.

The feed is vertically navigated and uses `Story` as its primary unit.

For Phase 3, items 4, 6 and social participation in item 7 are future vision.
Cards show only persisted title, synthesis Summary/Context preview, Topics,
publication timing, source/article counts and bookmark state. No media box,
Pulse preview, recommendation explanation or social action is simulated.

### Main actions

- open Story;
- view sources;
- open the Pulse;
- give an Opinion;
- bookmark;
- share.

Phase 3 implements open Story, view sources and bookmark. Pulse, Opinion and
share controls remain absent until their owning phases.

### Related decisions

- [ADR-0003 — Article != Story](../adr/0003-article-not-equal-story.md)
- [ADR-0008 — Recommendation Personalizes Discovery, Not Truth](../adr/0008-recommend-stories-not-truth.md)

---

## 2. Story Details

![Story details wireframe](wireframes/02-story-details.png)

### Purpose

Provide deeper understanding of an event before asking the user to engage with community discussion.

### Information hierarchy

The factual layer should appear before the social layer.

Typical content includes:

- title;
- what happened;
- context;
- key points;
- related entities;
- sources;
- Story updates when available;
- entry point to the Pulse.

Phase 3 implements persisted title, synthesis label/time, ordered Summary and
Context, related Topics/Entities, citations and current source publications.
“Key points,” Story updates/timeline and the Pulse entry point shown in the
vision are later-phase controls and do not receive placeholders.

Stale disclosure (#49): an Updating Story keeps its earlier synthesis visible
under a notice naming the synthesis time, with its citations and the current
sources listed separately; a Preparing Story shows no summary but its current
sources. Each summary passage names the publishers it cites, and publications
open on the publisher's own site in the system browser. The mobile
[README](../../mobile/README.md#story-details-and-sources) records the full
hierarchy and source-opening rules.

### UX rules

- factual content comes before community opinion;
- original sources remain accessible;
- `Explore Perspectives` is the primary social exploration action;
- `Give my Opinion` remains easy to access;
- AI-assisted synthesis must not be presented as an original source.

### Related decisions

- [ADR-0003 — Article != Story](../adr/0003-article-not-equal-story.md)
- [ADR-0004 — AI Is Not a Source of Truth](../adr/0004-ai-is-not-a-source.md)

---

## 3. The Pulse

![Pulse wireframe](wireframes/03-pulse.png)

### Purpose

Provide a structured overview of how participating Pulso users are currently positioning themselves around a Story.

This is one of the central screens of the product.

### Main elements

The screen may include:

- position distribution;
- participant count;
- main Perspectives;
- recurring arguments;
- relevant counterpoints;
- major areas of disagreement;
- access to individual Opinions;
- action to publish or update an Opinion.

Example position model:

```text
SUPPORT
OPPOSE
PARTIAL
UNDECIDED
```

### Distribution rule

Percentages represent participating Pulso users who declared a position.

They do not represent the general population.

The interface must communicate this clearly.

Recommended disclosure:

> Opinions from Pulso users. These figures do not constitute a public opinion poll.

### Counting semantics

The Pulse represents:

```text
one user
+
one current active position
+
one Story
```

Replies, Perspective memberships and `Represents me` interactions do not create additional weight in the distribution.

### Related decision

- [ADR-0007 — Pulse Counts Unique Users](../adr/0007-pulse-counts-unique-users.md)

---

## 4. Perspective Details

![Perspective details wireframe](wireframes/04-perspective.png)

### Purpose

Allow the user to understand one recurring viewpoint identified inside the discussion.

A Perspective is not a comment.

It is a system-derived representation of semantically related Opinions.

### Main elements

A Perspective may expose:

- title;
- synthesized explanation;
- number of related Opinions;
- recurring arguments;
- representative individual Opinions;
- relevant counterpoint;
- `Represents me` action.

### UX rules

System-generated Perspective synthesis must be clearly identifiable as synthesis.

It must never appear as if a specific user wrote the generated summary.

Individual Opinions remain accessible so users can inspect the contributions behind the Perspective.

### Phase 5 status

Implemented in #99 at `/perspectives/{perspectiveId}`: the system key terms
with "System label · not written by a person" (no generated title or
explanation, D-2 = A), the position, "Grouped by Pulso from N Opinions", up to
3 representative Opinions with the Phase 4 Represents me, report and reply
controls, and every member Opinion. Recurring arguments and Represents me on
the Perspective itself stay outside Phase 5. See the
[Phase 5 interaction boundary](#phase-5-interaction-boundary).

### Related decisions

- [ADR-0004 — AI Is Not a Source of Truth](../adr/0004-ai-is-not-a-source.md)
- [ADR-0006 — Opinion != Perspective](../adr/0006-opinion-not-equal-perspective.md)

---

## 5. Counterpoint

![Counterpoint wireframe](wireframes/05-counterpoint.png)

### Purpose

Make disagreement and qualification a normal part of navigating the discussion.

A user exploring an argument should be able to access a relevant Perspective that:

- challenges it;
- qualifies it;
- responds to it;
- introduces an important conflicting consideration.

### Navigation

Counterpoint relationships should support navigation in both directions.

```mermaid
flowchart LR
    A["Perspective A"]
    B["Perspective B"]

    A -->|"View counterpoint"| B
    B -->|"View related perspective"| A
```

The goal is not to artificially force balance between every possible view.

The goal is to prevent relevant disagreement from becoming structurally invisible.

### Phase 5 status

Implemented in #99. A Perspective's outgoing counterpoint is a card, "A view
on the same point from people who {oppose / support / partly agree}", with the
other Perspective's key terms and size; incoming relations from other
Perspectives appear under "Counterpoint of". Links are currently always mutual
(#96), so the card is the only one shown, on both sides. Both open the other Perspective, and back returns to the
first one where the reader left it. A Perspective without a counterpoint shows
no card and no placeholder ([ADR-0018](../adr/0018-counterpoint-is-a-derived-relation.md)).

### Related decisions

- [ADR-0006 — Opinion != Perspective](../adr/0006-opinion-not-equal-perspective.md)
- [ADR-0008 — Recommendation Personalizes Discovery, Not Truth](../adr/0008-recommend-stories-not-truth.md)

---

## 6. Give My Opinion

![Publish opinion wireframe](wireframes/06-publish-opinion.png)

### Purpose

Capture a user's current position and main reasoning in a structured form.

### Main interaction

The user:

1. selects a position;
2. writes their main argument;
3. optionally selects contributing factors when available;
4. publishes the Opinion.

Initial position options are:

```text
SUPPORT
OPPOSE
PARTIAL
UNDECIDED
```

The exact labels and optional factors may vary according to the Story when justified by the product experience.

### User expectation

The interface should explain that the argument may be semantically grouped with similar Opinions.

Suggested explanation:

> Your argument may be grouped with similar opinions to help represent the main Perspectives in the community.

Publishing creates an individual Opinion.

The system may later associate that Opinion with an existing Perspective or derive a new Perspective.

### Related decisions

- [ADR-0005 — Asynchronous Processing with Celery](../adr/0005-asynchronous-processing-with-celery.md)
- [ADR-0006 — Opinion != Perspective](../adr/0006-opinion-not-equal-perspective.md)
- [ADR-0007 — Pulse Counts Unique Users](../adr/0007-pulse-counts-unique-users.md)

---

## 7. Individual Opinions

![Individual opinions wireframe](wireframes/07-individual-opinions.png)

### Purpose

Preserve access to what individual people actually wrote.

Individual Opinions remain important, but they are a deeper layer than Perspectives in the primary discussion experience.

### Main elements

An Opinion may expose:

- author;
- publication time;
- declared position;
- original argument;
- `Represents me`;
- replies;
- share action.

### Interaction model

Pulso avoids using a generic `Like` as the primary social signal.

`Represents me` has a more specific meaning:

> This argument adequately represents my view on this point.

It measures representativeness, not popularity.

It does not create an additional position in the Pulse.

### Related decisions

- [ADR-0006 — Opinion != Perspective](../adr/0006-opinion-not-equal-perspective.md)
- [ADR-0007 — Pulse Counts Unique Users](../adr/0007-pulse-counts-unique-users.md)

---

# Future / Post-MVP UX

The domain is designed to retain enough information for opinion evolution, but the following screens are not part of the primary MVP UI.

They remain documented as product direction and validation material.

---

## 8. Pulse Evolution

![Pulse evolution wireframe](wireframes/08-pulse-evolution.png)

### Purpose

Show how the aggregate discussion changes over time.

Possible information includes:

- historical position distribution;
- meaningful changes in support or opposition;
- percentage of participants who changed position;
- relevant Story updates near significant changes.

Conceptually:

```text
Story evolves
     ↓
new information appears
     ↓
users reconsider positions
     ↓
Pulse distribution changes
```

Correlation between a Story update and a change in the Pulse must not automatically be presented as causation.

### Related decision

- [ADR-0007 — Pulse Counts Unique Users](../adr/0007-pulse-counts-unique-users.md)

---

## 9. Position Change

![Position change wireframe](wireframes/09-position-change.png)

### Purpose

Allow users to update their current position without necessarily erasing their previous position from historical data.

Example:

```text
Before:
OPPOSE

Now:
PARTIAL

What changed your view?
[________________________]
```

Only the current active position contributes to the current Pulse.

Previous positions may support future personal and collective evolution features.

### Privacy note

Whether a user's position history becomes publicly visible is intentionally undecided and requires a separate privacy/product decision.

### Related decision

- [ADR-0007 — Pulse Counts Unique Users](../adr/0007-pulse-counts-unique-users.md)

---

# Core UX principles

## Facts before discussion

Users should be able to understand the event and inspect its sources before engaging with public opinion.

```text
Story
  ↓
Facts and context
  ↓
Sources
  ↓
Pulse
```

---

## Sources remain accessible

Pulso can summarize and organize information, but the original source material must remain reachable from the Story experience.

See:

- [ADR-0004 — AI Is Not a Source of Truth](../adr/0004-ai-is-not-a-source.md)

---

## Perspectives before comment volume

The social experience is organized around recurring Perspectives rather than an endless chronological comment list.

```text
Story
  ↓
Pulse
  ↓
Perspectives
  ↓
Arguments / Counterpoints
  ↓
Individual Opinions
```

Individual Opinions remain available for transparency and nuance.

---

## Synthesis must be identifiable

The UI must distinguish:

```text
publisher content
user-authored content
system-generated synthesis
```

A Story summary or Perspective summary must not be presented as direct human authorship when it is system-generated.

---

## Representation is not popularity

`Represents me` replaces a generic Like as the primary signal for argument identification.

It means:

```text
this argument represents my view
```

not:

```text
I like this content
```

and not:

```text
add another vote to this position
```

---

## Disagreement remains discoverable

Relevant counterpoints should be part of normal navigation.

The product should help users understand both arguments close to their current view and arguments that meaningfully challenge it.

---

## Personalization does not change the Story

Feed ranking may vary between users.

The underlying Story does not.

```text
User A feed ≠ User B feed

but

Story X for User A = Story X for User B
```

Shared Story facts, sources, Pulse distribution and Perspective state are not rewritten according to user preference.

See:

- [ADR-0008 — Recommendation Personalizes Discovery, Not Truth](../adr/0008-recommend-stories-not-truth.md)

---

# MVP coverage

The primary MVP UX includes:

| Experience | MVP |
| --- | :---: |
| Feed | ✅ |
| Story Details | ✅ |
| Source access | ✅ |
| Pulse distribution | ✅ |
| Perspective exploration | ✅ |
| Counterpoint exploration | ✅ |
| Publish Opinion | ✅ |
| `Represents me` | ✅ |
| Individual Opinions | ✅ |
| Replies | ✅ |
| Bookmark | ✅ |
| Pulse Evolution UI | Later |
| Position History UI | Later |

The data model may support some later experiences before their dedicated UI is implemented.

Phase 3 implements Feed, Story Details, Source access and Bookmark (Saved).
The remaining MVP experiences belong to later phases and have no UI yet.

---

# Wireframe status

These wireframes represent the current product hypothesis.

They are expected to evolve as implementation exposes constraints and usability testing provides evidence.

They should be treated as:

```text
product documentation
+
interaction specification
+
implementation reference
```

and not as final visual design.

Visual language, spacing, typography, component styling and animation are defined by the [approved Phase 7 screens](phase-7/README.md).

---

## Files

```text
docs/ux/
├── README.md
├── phase-7/
│   ├── README.md
│   └── boards/
└── wireframes/
    ├── 01-feed.png
    ├── 02-story-details.png
    ├── 03-pulse.png
    ├── 04-perspective.png
    ├── 05-counterpoint.png
    ├── 06-publish-opinion.png
    ├── 07-individual-opinions.png
    ├── 08-pulse-evolution.png
    └── 09-position-change.png
```

---

## Related documentation

- [Architecture](../architecture/)
- [Architecture Decision Records](../adr/)
- [ADR-0003 — Article != Story](../adr/0003-article-not-equal-story.md)
- [ADR-0004 — AI Is Not a Source of Truth](../adr/0004-ai-is-not-a-source.md)
- [ADR-0006 — Opinion != Perspective](../adr/0006-opinion-not-equal-perspective.md)
- [ADR-0007 — Pulse Counts Unique Users](../adr/0007-pulse-counts-unique-users.md)
- [ADR-0008 — Recommendation Personalizes Discovery, Not Truth](../adr/0008-recommend-stories-not-truth.md)
- [ADR-0022 — Engagement Is a Habit with an End](../adr/0022-engagement-is-a-habit-with-an-end.md)
- [Approved Phase 7 screens](phase-7/README.md)

## Phase 4 interaction boundary

### Phase 4 route map

The #62 Story discussion route sits above the existing Feed/Saved stack.
Opening it from a Story returns to that Story on back; a cold deep link has
Feed beneath it.

- `/stories/{storyId}`: facts, sources, then a single Discussion entrance.
- `/stories/{storyId}/opinions`: newest-first, position-filtered Opinions and
  the viewer's private participation banner.
- `/stories/{storyId}/opinions/compose`: publish, edit or withdraw an Opinion.
- `/opinions/{opinionId}`: a flat, oldest-first conversation. An Opinion
  tombstone keeps existing replies visible and shows “Replies are closed.”
  A cold thread link opens with Feed beneath it.

The list labels opinions as people's views rather than facts. A representation
count is informational; it is not a vote or an order for the list.


Phase 4 supports opening a Story's discussion, filtering by position,
publishing one position and argument, editing/withdrawing it, flat replies,
“Represents me” on Opinions, and private reporting. Show empty, unavailable,
moderated and deleted states without leaking hidden content. In Phase 4
itself grouping did not exist, so “grouped with similar opinions” was not
used; Phase 5 lifts that restriction and the composer now carries the
grouping helper (#93). Pulse percentages, counts by position, “most
relevant”, sharing, contributing factors, position-change reasons and public
profiles are outside Phase 4.


### Represents me copy

Use “Represents me” for the argument, not the author's position. Show
plain-language helper text such as “This argument represents my view. This is
not a vote.” If the argument was edited, explain that the mark refers to the
previous version and can be removed and added again for the new version.


### Opinion composer copy

| State | Shown to the reader |
| --- | --- |
| Position and argument | “You have one Opinion per Story. Your position counts once, however much you write.” |
| Guidance | “Comment on the event, not on other people.” |
| Missing public name | “Choose a display name” before publishing. A pseudonym is fine; the login name is not used. |
| Publish not found after reconciliation | “Not published.” Offer “Try again” with the same request or “Discard”. |
| Revision conflict | “Your Opinion changed on another device.” Offer to reload the current revision. |
| Confirm deletion | “Delete your Opinion? Your position on this Story will be withdrawn. Replies from others stay visible.” |


### Marking and reporting copy

| State | Shown to the reader |
| --- | --- |
| Mark | “Represents me”; show the public count beside the action and announce the selected state. |
| Screen-reader hint | “Marks that this argument represents your view. It is not a vote and does not change your position.” |
| Own Opinion | “Your own Opinion.” The mark control is disabled. |
| Earlier revision | “Edited after you marked it.” Offer “Keep” and “Mark again”. |
| Report confirmed | “Thanks. Pulso's team will review it.” |
| Existing private report | “You reported this.” Offer “Change report reason”. |


## Phase 5 interaction boundary

Phase 5 adds the Pulse, Perspectives and counterpoints. Wire contracts are in
[`docs/contracts/opinion-engine`](../contracts/opinion-engine/README.md); the
rules are in the [Opinion Engine design](../architecture/opinion-engine.md).

### Phase 5 route map

- `/stories/{storyId}`: facts and sources first. Its single Discussion
  entrance opens the Pulse (implemented, #93).
- `/stories/{storyId}/pulse` (implemented, #93) shows:
  - the disclosure;
  - the distribution and participant count;
  - Perspectives grouped by position;
  - "N Opinions not in a Perspective" with a link to the Phase 4 list filtered
    by that position (`/stories/{storyId}/opinions?position={POSITION}`);
  - the composer action.
- `/perspectives/{perspectiveId}` (implemented, #99) shows:
  - the system label;
  - "Grouped by Pulso from N Opinions";
  - up to 3 representative Opinions;
  - all member Opinions;
  - the counterpoint and "Counterpoint of" links.
- The Phase 4 routes are unchanged. Cold deep links to the Pulse or a
  Perspective open with Feed beneath them.

### Phase 5 copy

| State | Shown to the reader |
| --- | --- |
| Pulse disclosure | "Opinions from Pulso users. These figures do not constitute a public opinion poll." |
| Fewer than 10 participants | Counts only, plus "Percentages appear once 10 people take part." |
| No Perspectives yet | "No Perspectives yet. They appear when at least 3 Opinions make a similar point." |
| Refreshing | "Updating Perspectives…" while the previous Perspectives stay visible |
| System label | "System label · not written by a person" beside the key terms |
| Counterpoint card | "A view on the same point from people who {oppose / support / partly agree}" |
| Perspective changed | "This Perspective changed as new Opinions arrived." with "Back to the Pulse" |
| Own membership | "Your Opinion is in this Perspective." |
| Composer helper | "Your argument may be grouped with similar opinions to help represent the main Perspectives in the community." |

The Pulse, the composer helper and the copy rows above that the Pulse uses
(disclosure, fewer than 10 participants, no Perspectives yet, refreshing,
system label, own membership) are implemented in #93. The Perspective
detail rows (counterpoint card, Perspective changed) are implemented in #99.

The Phase 4 restriction on "grouped with similar opinions" is lifted: grouping
now exists. Perspective size is shown as "N Opinions", never as a share of the
Pulse. Perspectives are ordered by size. Counterpoint copy names the other
position only; it never says that a view refutes another or is correct.

Still outside this phase:
- Represents me on Perspectives;
- recurring arguments inside a Perspective;
- generated Perspective titles;
- Pulse evolution and position history;
- "most relevant" sorting;
- sharing, contributing factors and public profiles.

## Phase 6 interaction boundary

Phase 6 adds the For you order, its explanation and its controls. Wire
contracts are in
[`docs/contracts/recommendation`](../contracts/recommendation/README.md); the
rules are in the [Recommendation design](../architecture/recommendation.md).

### Phase 6 route map

- `/` (#136): the Feed gains a control with **For you** (default) and
  **Latest**. Each mode keeps its own list and scroll position.
- `/personalization/notice` (#134): the notice, shown before For you is used for
  the first time and again when it changes.
- `/personalization/areas` (#134): choose zero to eight areas. Skip is as
  visible as Continue.
- `/personalization` (#134): areas, pause or resume, reset, the notice text and
  data licences. Opened from the account area of the Feed header.

```mermaid
flowchart LR
    Feed["Feed: For you"] -->|notice not seen| Notice["Notice"]
    Notice -->|Continue| Areas["Choose areas"]
    Notice -->|Not now| Latest["Feed: Latest"]
    Areas -->|Continue or Skip| Feed
    Feed <-->|one tap| Latest
    Feed --> Settings["Personalization"]
    Settings --> Areas
```

### Phase 6 notice

> **How For you works**
>
> For you orders Stories by what seems to interest you. It never changes what a
> Story says.
>
> **What Pulso uses**
> - the areas you choose;
> - the Stories you save and the discussions you join;
> - the Stories you mark "Not interested";
> - the Stories you open;
> - about how long you read them: under 10 seconds, 10 to 30 seconds, 30 seconds
>   to 2 minutes, or longer;
> - the sources you open;
> - which For you cards appeared on your screen.
>
> **What Pulso never uses to order your feed**
> - your position or the text of your Opinions and replies;
> - what you mark as "Represents me";
> - how popular a Story is.
>
> **How long it is kept**
> What you open and read, and which cards appeared, is deleted automatically
> after 30 days. "Not interested" is kept for 90 days. Latest also records which
> cards appeared, for 30 days, but that never changes your feed.
>
> **You are in control**
> In Personalization you can pause or reset at any time. Pausing stops the
> recording of what you open and read, and stops its use, but keeps what is
> stored until it expires. Reset deletes your areas, your "Not interested"
> choices, what you opened and read, and the record of For you cards right away.

The text must match what is stored. A change in stored data changes this text
and its version. "Continue" acknowledges it; "Not now" opens Latest and stores
nothing.

### Phase 6 copy

| State | Shown to the reader |
| --- | --- |
| `INTEREST_AREA` | "Close to your interest in {area}" |
| `SIMILAR_TO_SAVED` | "Similar to Stories you saved" |
| `SIMILAR_TO_DISCUSSED` | "Similar to Stories you discussed" |
| `SIMILAR_TO_READ` | "Similar to Stories you read" |
| `RECENT` | "Recent" |
| `EXPLORATION` | "Something different from your usual" |
| Dismiss a card | "Not interested", then "You will see fewer Stories like this." with "Undo" |
| Dismissal not confirmed | The card returns with "Pulso could not confirm “Not interested”. Try again." |
| Undo not confirmed | The card stays hidden with "Pulso could not undo this. Try again." and "Undo" |
| No signals yet | Latest order, with "Choose areas or save Stories to make this feed yours." and "Choose areas" |
| Paused | Latest only, with "Personalization is paused." and "Resume" |
| For you failed | "For you could not be loaded." with "Try again" and "Show Latest" |
| End of the order | "You have reached the end of this selection." with "Refresh" and "Show Latest" |
| Order expired | "This selection has expired. Refresh to get a new one." with "Refresh" and "Show Latest" |
| Pause | "Pulso stops recording what you open and read, and stops using it. Pausing does not delete: what is already stored about your reading is deleted after 30 days. Your areas and "Not interested" choices stay." |
| Reset | "Deletes your areas, your "Not interested" choices, what you opened and read, and the record of For you cards now. Your saved Stories and Opinions stay, but earlier ones no longer shape your feed." |
| Reset while paused | The same, plus "Personalization stays paused." |
| Data licences | "For you uses weights learned from “Articles sharing and reading from CI&T Deskdrop”, a public dataset made available under the Database Contents License (DbCL) 1.0 and the Open Database License (ODbL) 1.0. What you do in Pulso does not train them." with links to the dataset and both licences |
| Licence link not opened | "The page could not be opened on this device. Try again." |
| Notice changed, app without its text | "The notice about personalization has changed, and this version of the app cannot show it. Update Pulso to use For you. Until then, Pulso records nothing new about your reading." with "Show Latest" |

| Area | Label |
| --- | --- |
| `WORLD_POLITICS` | World politics |
| `WAR_CONFLICT` | War and conflict |
| `CRIME_JUSTICE` | Crime and justice |
| `BUSINESS_ECONOMY` | Business and economy |
| `TECHNOLOGY` | Technology |
| `SCIENCE_ENVIRONMENT` | Science and environment |
| `HEALTH` | Health |
| `CULTURE_SPORT` | Culture and sport |

A reason is general: it never names the saved Story, a position or an Opinion,
because people nearby may see the screen. An area appears only as the reader's
own choice, never as a label of the Story. Modes never switch silently, and the
reset action is on the same screen as pause.

Still outside this phase:
- following topics, entities or sources;
- choosing how much of the feed is exploration;
- search and notifications;
- content in Portuguese.

## Phase 7 interaction boundary

Phase 7 gives the existing screens a visual identity, in light and dark. The
[approved screens](phase-7/README.md) show them, and
[ADR-0022](../adr/0022-engagement-is-a-habit-with-an-end.md) sets the limits of
engagement. No API contract changes. This section is approved, and each item names
its issue. **Implemented so far:** Licences (#166), the position names and "See all
Opinions with this position" (#167). Copy from earlier phases stays the same unless
this section changes it.

### Position names

One set of names for the whole app (#167). It replaces "Partly", "Partial" and
"Undecided".

| Value | The position | What a person does |
| --- | --- | --- |
| `SUPPORT` | Support | Supports |
| `OPPOSE` | Oppose | Opposes |
| `PARTIAL` | Partly support | Partly supports |
| `UNDECIDED` | Still forming a view | Still forming a view |

The first form is for options, filters and the Pulse. The second is for the tag
beside an author or on a Perspective.

### Phase 7 behavior

One route is added, `/licences`:

```mermaid
flowchart LR
    Account["Account area of Feed and Saved"] -->|Licences| Licences["Licences /licences"]
    Licences -. back .-> Account
```

A cold link to it needs a signed-in account, like Personalization, and has Feed
beneath it.

- **Licences (#166).** A screen with the copyright notice and the full licence text of
  each font and icon set in the app, readable offline once the app is open. It opens from the account
  area, and from the account sheet once #169 is done. It has no board and uses the
  shared components.
- **Account sheet (#169).** The user icon on Feed and Saved opens a sheet with the
  account, Personalization, Display name, Licences and Sign out. The logo takes the place of
  the "Feed" title on screen; screen readers still announce "Feed".
- **Feed card (#171).** Up to two Topics and the time of the latest publication,
  title, summary, sources and articles. Context stays in the Story. No participant,
  Opinion or popularity number. In For you, a strip at the foot joins the reason and
  "Not interested".
- **Saved (#172).** "New reporting since you saved it" appears when
  `last_published_at` is later than `saved_at`. A new summary alone does not count.
  An older publication that Pulso imports late does not trigger it.
- **Pulse (#174).** "You" marks the reader's own position, and only the reader sees
  it. "Give my Opinion" or "Edit my Opinion" stays fixed at the bottom.
- **Counterpoint card (#176).** Position, key terms, system label and size. No
  quote: the contract does not send one.
- **After publishing (#177).** The reader returns to the Pulse with a confirmation
  that appears once.
- **Personalization (#179).** Settings link to the full notice instead of repeating
  it.

#### Position before the Pulse (#178)

```mermaid
flowchart TD
    Open["Open the Pulse"] --> Has{"Position on this Story, zero participants, or participation unknown?"}
    Has -->|yes| Pulse["The Pulse"]
    Has -->|no| Ask["Where do you stand?"]
    Ask -->|Show the Pulse| Pulse
    Ask -->|Continue to my Opinion| Composer["Composer, with the choice filled in"]
    Composer -->|Publish| Pulse
```

- No number, bar or Perspective is shown or announced before the choice.
- No option is preselected, and "Show the Pulse" works without choosing.
- Choosing publishes, sends and stores nothing. The choice stays in memory, never in
  a route.
- After "Show the Pulse", the question does not return for that Story until the app
  restarts.

### Phase 7 copy

| State | Shown to the reader |
| --- | --- |
| Position before the Pulse | "Where do you stand?", "Choose before you see how others answered. Nothing is published yet." with "Continue to my Opinion" and "Show the Pulse" |
| Reader's own position | "You" beside the position |
| Opinion published | "Your Opinion is published." and "Your position counts once in the Pulse. Pulso will look for Opinions that make a similar point." |
| Saved Story with news | "New reporting since you saved it" |
| All Opinions of a position | "See all Opinions with this position" |
| Account sheet | "Signed in as {username}"; "Personalization", "Display name" with "Shown beside your Opinions and replies", "Licences" with "Fonts and icons used in Pulso", and "Sign out" |
| Personalization settings | "How For you works" with "Read the full notice" |

Outside this phase:
- endless scroll, streaks, rewards for time, urgency and notifications (ADR-0022);
- Pulse history and position changes;
- images, search, sharing and public profiles;
- an interface in Portuguese.
