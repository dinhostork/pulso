# Phase 7: approved screens and visual identity

These are the approved screens of Phase 7, Branding and UI (v0.8.0), approved on
2026-12-26. They redesign the screens that already exist, in light and dark.
**The app does not follow them yet**: issues #165 to #180 apply them, one part at a
time. The tokens below (#165), the logo, the icons and the splash screen (#166)
are applied.

- Copy and behavior are in the [UX README](../README.md#phase-7-interaction-boundary).
  When a board disagrees with it, the README wins.
- Color values are in the tables below. The boards are compressed images, so do
  not pick colors from them.
- The engagement rules are in
  [ADR-0022](../../adr/0022-engagement-is-a-habit-with-an-end.md).
- Font and icon licences are in [Fonts and icons](../../licenses/fonts-and-icons.md).

People, publications and Stories on the boards are fictional, including the
Stories set in real places.

## Boards

| Group | Screens | Boards | Applied in |
| --- | --- | --- | --- |
| Base | `base-01` to `base-04` | [light](boards/base-light.png), [dark](boards/base-dark.png) | #166, #169 |
| Entry | `entry-01` to `entry-06` | [light](boards/entry-light.png), [dark](boards/entry-dark.png) | #170 |
| Feed | `feed-01` to `feed-09` | [light](boards/feed-light.png), [dark](boards/feed-dark.png) | #171 |
| Saved | `saved-01` to `saved-05` | [light](boards/saved-light.png), [dark](boards/saved-dark.png) | #172 |
| Story | `story-01` to `story-06` | [light](boards/story-light.png), [dark](boards/story-dark.png) | #173 |
| Sources | `sources-01` to `sources-04` | [light](boards/sources-light.png), [dark](boards/sources-dark.png) | #173 |
| Pulse | `pulse-01` to `pulse-08` | [light](boards/pulse-light.png), [dark](boards/pulse-dark.png) | #174, #177 (`pulse-08`), #178 (`pulse-07`) |
| Perspective | `perspective-01` to `perspective-05` | [light](boards/perspective-light.png), [dark](boards/perspective-dark.png) | #176 |
| Discussion | `opinions-01` to `04`, `compose-01` to `05`, `thread-01` to `04`, `report-01`, `display-name-01` and `02` | [light](boards/discussion-light.png), [dark](boards/discussion-dark.png) | #175, #177 (`compose`) |
| Personalization | `personalization-01` to `personalization-08` | [light](boards/personalization-light.png), [dark](boards/personalization-dark.png) | #179 |
| Decisions | Original design beside the approved version | [light](boards/decisions-light.png), [dark](boards/decisions-dark.png) | |

Each screen is 390 points wide. "Full length" means that the board shows the whole
scroll; in the app, the bottom button or tab bar stays fixed.

### States without a board

These states exist in the app and were not drawn. They keep their documented copy
and use the shared notice, full-screen state and options:

- Feed: selection expired, dismissal or Undo not confirmed, notice changed, and
  failure to load the next page;
- Saved: refresh error, page error and expired list;
- composer: missing display name and "Your Opinion changed on another device.";
- Opinions and replies: deleted or moderated content, "Edited after you marked
  it.", and a report already sent;
- Sources: context changed and link unavailable.

The Licences screen (#166) and its row in the account sheet were added after the
approval and have no board either.

Small phones, landscape, tablets and enlarged text were not drawn either. The
issues check small phones and enlarged text.

## Composition rules

1. **The typeface says whose voice it is.** Newsreader is only for reporting: Story
   titles. Inter is for the interface, for summaries and for everything people
   write.
2. **The background changes when discussion starts.** Facts use `bg/canvas`; the
   Pulse, Perspectives, Opinions, composer and replies use `bg/discussion`.
3. **A position always has a shape, a name and a color**: circle for support,
   square for oppose, half circle for partly support, ring for still forming a
   view. Color is never the only sign.
4. **Text written by the system has a dashed label.**
5. **One primary action per screen.**
6. **Touch targets are at least 44 by 44, and 48 on Android**, with 8 between
   neighbors. Extend the touch area when the drawing is smaller.
7. **Text follows the system size.** Cards and buttons grow; they never cut text.
8. **Icons are Lucide**, with one stroke width. Emoji are never icons.

## Tokens

### Color

| Token | Light | Dark | Use |
| --- | --- | --- | --- |
| `bg/canvas` | `#FAFAF7` | `#0E0F13` | Screens with facts |
| `bg/surface` | `#FFFFFF` | `#171920` | Cards, fields and bars |
| `bg/sunken` | `#F1F1EC` | `#1F222B` | Strips and quiet notices |
| `bg/discussion` | `#FBF5EC` | `#1E1C17` | Screens with discussion |
| `text/primary` | `#14161F` | `#ECEDF1` | Main text |
| `text/secondary` | `#4A4F5C` | `#B5B9C4` | Supporting text |
| `text/tertiary` | `#666B7A` | `#8E93A2` | Dates and hints |
| `border/subtle` | `#E3E3DD` | `#2A2D37` | Dividers and skeletons; carries no meaning |
| `border/strong` | `#838893` | `#7A7F8C` | Limits of fields and controls |
| `brand/primary` | `#3730A3` | `#A5B4FC` | Primary action, links and selection |
| `brand/on-primary` | `#FFFFFF` | `#13154A` | Text on the primary action |
| `brand/soft` | `#ECEDFF` | `#23264A` | Selected background |
| `brand/pulse` | `#FF5A4E` | `#FF7A6E` | Dot of the logo and of the Pulse |
| `position/support` | `#0F766E` | `#5EEAD4` | |
| `position/support-soft` | `#E3F3F1` | `#10302D` | |
| `position/oppose` | `#A94D08` | `#FDBA74` | |
| `position/oppose-soft` | `#FBEEDF` | `#33240F` | |
| `position/partial` | `#6D28D9` | `#C4B5FD` | |
| `position/partial-soft` | `#F0EAFD` | `#261E3D` | |
| `position/undecided` | `#5B6577` | `#CBD5E1` | |
| `position/undecided-soft` | `#ECEFF4` | `#232832` | |
| `status/danger` | `#B3261E` | `#FF8A80` | Errors and deletion |
| `status/system` | `#5B5F6B` | `#A9AEBB` | Dashed system label |

Two light values differ from the original design, because they failed the contrast
minimum: `position/oppose` was `#B45309` (4.40 on its soft background) and
`border/strong` was `#8A8F9A` (2.80 on `brand/soft`).

### Type

| Role | Typeface | Size / line | Letter spacing |
| --- | --- | --- | --- |
| Story title | Newsreader SemiBold | 26 / 32 | 0 |
| Card title | Newsreader SemiBold | 20 / 26 | 0 |
| Screen title | Inter Bold | 22 / 28 | -1% |
| Large number | Inter Bold | 32 / 36 | -2% |
| Body large | Inter Regular | 16 / 24 | 0 |
| Body | Inter Regular | 15 / 22 | 0 |
| Label, number | Inter SemiBold | 15 / 20 | 0 |
| Small label | Inter Medium | 13 / 18 | 0 |
| Caption | Inter Regular | 13 / 18 | 0 |
| Overline | Inter SemiBold, uppercase | 12 / 16 | 6% |

The original design also had a serif style for quotes. It is not used, because of
rule 1. The wordmark is Space Grotesk Bold, drawn as outlines.

### Spacing and shape

- Spacing: 4, 8, 12, 16, 20, 24, 32 and 40.
- Radius: 6, 12, 20 and pill (999).

### Contrast

WCAG 2 ratios, rounded down. The minimum is 4.5 for text and 3 for borders and
symbols that carry meaning.

| Foreground | Background | Minimum | Light | Dark |
| --- | --- | :---: | ---: | ---: |
| `text/primary` | `bg/canvas` | 4.5 | 17.24 | 16.37 |
| `text/primary` | `bg/surface` | 4.5 | 18.03 | 15.00 |
| `text/primary` | `bg/sunken` | 4.5 | 15.91 | 13.57 |
| `text/primary` | `bg/discussion` | 4.5 | 16.64 | 14.55 |
| `text/primary` | `brand/soft` | 4.5 | 15.56 | 12.40 |
| `text/primary` | `position/support-soft` | 4.5 | 15.76 | 12.10 |
| `text/primary` | `position/oppose-soft` | 4.5 | 15.80 | 12.82 |
| `text/primary` | `position/partial-soft` | 4.5 | 15.36 | 13.44 |
| `text/primary` | `position/undecided-soft` | 4.5 | 15.64 | 12.63 |
| `text/secondary` | `bg/canvas` | 4.5 | 7.83 | 9.76 |
| `text/secondary` | `bg/surface` | 4.5 | 8.18 | 8.94 |
| `text/secondary` | `bg/sunken` | 4.5 | 7.22 | 8.09 |
| `text/secondary` | `bg/discussion` | 4.5 | 7.55 | 8.67 |
| `text/secondary` | `brand/soft` | 4.5 | 7.06 | 7.39 |
| `text/secondary` | `position/support-soft` | 4.5 | 7.15 | 7.21 |
| `text/secondary` | `position/oppose-soft` | 4.5 | 7.17 | 7.64 |
| `text/secondary` | `position/partial-soft` | 4.5 | 6.97 | 8.01 |
| `text/secondary` | `position/undecided-soft` | 4.5 | 7.10 | 7.53 |
| `text/tertiary` | `bg/canvas` | 4.5 | 5.08 | 6.24 |
| `text/tertiary` | `bg/surface` | 4.5 | 5.31 | 5.72 |
| `text/tertiary` | `bg/sunken` | 4.5 | 4.69 | 5.17 |
| `text/tertiary` | `bg/discussion` | 4.5 | 4.90 | 5.54 |
| `brand/primary` | `bg/canvas` | 4.5 | 9.49 | 9.60 |
| `brand/primary` | `bg/surface` | 4.5 | 9.93 | 8.80 |
| `brand/primary` | `bg/sunken` | 4.5 | 8.76 | 7.96 |
| `brand/primary` | `bg/discussion` | 4.5 | 9.16 | 8.53 |
| `brand/primary` | `brand/soft` | 4.5 | 8.57 | 7.27 |
| `status/danger` | `bg/canvas` | 4.5 | 6.25 | 8.39 |
| `status/danger` | `bg/surface` | 4.5 | 6.53 | 7.68 |
| `status/danger` | `bg/sunken` | 4.5 | 5.76 | 6.95 |
| `status/danger` | `bg/discussion` | 4.5 | 6.03 | 7.45 |
| `status/system` | `bg/canvas` | 4.5 | 6.09 | 8.62 |
| `status/system` | `bg/surface` | 4.5 | 6.37 | 7.90 |
| `status/system` | `bg/sunken` | 4.5 | 5.62 | 7.15 |
| `status/system` | `bg/discussion` | 4.5 | 5.88 | 7.66 |
| `brand/on-primary` | `brand/primary` | 4.5 | 9.93 | 8.53 |
| `position/support` | `position/support-soft` | 4.5 | 4.78 | 9.57 |
| `position/support` | `bg/surface` | 4.5 | 5.47 | 11.86 |
| `position/support` | `bg/discussion` | 4.5 | 5.04 | 11.50 |
| `position/oppose` | `position/oppose-soft` | 4.5 | 4.90 | 8.89 |
| `position/oppose` | `bg/surface` | 4.5 | 5.59 | 10.40 |
| `position/oppose` | `bg/discussion` | 4.5 | 5.16 | 10.09 |
| `position/partial` | `position/partial-soft` | 4.5 | 6.05 | 8.51 |
| `position/partial` | `bg/surface` | 4.5 | 7.10 | 9.50 |
| `position/partial` | `bg/discussion` | 4.5 | 6.55 | 9.22 |
| `position/undecided` | `position/undecided-soft` | 4.5 | 5.09 | 9.95 |
| `position/undecided` | `bg/surface` | 4.5 | 5.87 | 11.82 |
| `position/undecided` | `bg/discussion` | 4.5 | 5.42 | 11.46 |
| `border/strong` | `bg/canvas` | 3 | 3.39 | 4.78 |
| `border/strong` | `bg/surface` | 3 | 3.55 | 4.38 |
| `border/strong` | `bg/sunken` | 3 | 3.13 | 3.96 |
| `border/strong` | `bg/discussion` | 3 | 3.27 | 4.24 |
| `border/strong` | `brand/soft` | 3 | 3.06 | 3.62 |
| `brand/pulse` | `bg/canvas` | 3 | 2.94* | 7.53 |
| `brand/pulse` | `bg/surface` | 3 | 3.07 | 6.90 |
| `brand/pulse` | `bg/discussion` | 3 | 2.83* | 6.69 |

\* Below the minimum. `brand/pulse` is decorative: it always comes with text, and it
is never the only sign of anything.

## Motion and haptics

An animation answers an action or shows a change. There are at most one or two per
screen, they never block a tap, and they use only transform and opacity.

| Moment | Duration | Haptic | With reduced motion |
| --- | --- | --- | --- |
| Opening the app: bars grow, the dot comes last | 480 ms, once per cold start | None | Still logo |
| For you and Latest: the bar slides, the list cross-fades | 200 ms | None | Direct change |
| Save, after the server confirms | 240 ms, spring | Light | Icon changes |
| "Not interested": the card leaves, the notice with Undo enters | 120 ms out, 200 ms in | None | Direct change |
| Pulse bars grow; numbers are readable from the first frame | 600 ms, 60 ms between rows, once per visit | None | Bars ready |
| Represents me: the outline fills and the icon becomes a check | 200 ms | Light | Direct change |
| Opinion published: "You" appears and the bar grows | 320 ms | Success | Chip and bar ready |
| Opening a counterpoint; back reverses it | 320 ms | None | No movement |
| End of the selection: one beat of the symbol | 700 ms, once | None | Still symbol |
| Loading to content: cross-fade at the same size | 160 ms | None | Direct change |

Duration tokens: `fast` 120, `base` 200, `slow` 320 and `reveal` 600 ms. The other
values are named exceptions. Entries use `cubic-bezier(.2, 0, 0, 1)`, and exits are
shorter than entries. Skeletons have no shimmer.

The opening takes over from the splash screen, which already shows the complete logo:
the logo stays still for 120 ms, shrinks for 120 ms, and then the 480 ms of the table
start.

The opening and the shared helpers are applied (#168); each other moment comes with the
issue of its screen.

## Known limits

- The boards were drawn outside the design file, from its tokens and components.
- The timing was checked in a browser, not on a phone.
- No reader has tested these screens. #180 records what was verified in the app.
