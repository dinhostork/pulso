# Mobile bootstrap

> Setting up the whole project (backend + mobile) for the first time? Start
> at [`docs/development.md`](../docs/development.md) instead; come back here
> for mobile-specific depth.

Pulso's Expo/TypeScript React Native app. Phases 3 to 5 are
implemented. Mobile Feed (Phase 3): the transport, DTO-decoding and server-state boundary, sign-in
with account-isolated sessions, the paginated Story Feed, Story details with
citations and source lists, the OS-browser publisher hand-off, bookmarks and
the Saved tab, and qualified FeedImpression reporting. Opinion Core (Phase 4):
publishing, editing and deleting Opinions, replies, `Represents me` and reports.
Opinion Engine (Phase 5): the [Pulse](#pulse) and [Perspective](#perspective)
screens. Everything reads the real backend API; there is no fake runtime
dataset. See the
[root README](../README.md) for the product, the
[Mobile Feed architecture](../docs/architecture/mobile-feed.md) for the
contract, [module boundaries](../docs/architecture/module-boundaries.md) for
ownership, and the
acceptance records for [Phase 3](../docs/acceptance/phase-3-mobile-feed.md),
[Phase 4](../docs/acceptance/phase-4-opinion-core.md) and
[Phase 5](../docs/acceptance/phase-5-opinion-engine.md) for native evidence and
known limitations.

## Runtime and dependencies

Use Node **24.20.0** (`.nvmrc`) and npm (bundled with Node; this project was
set up with npm **11.19.0**). Node 24 is the current LTS line. `nvm` reads
`.nvmrc` directly; other version managers (volta, fnm, mise) either read the
same file or accept it as `.node-version` via a symlink/config of your own.

`package.json` declares dependencies; `package-lock.json` records exact
resolved versions and is the single committed lockfile — install with `npm ci`
(or `npm install`, which also respects the lockfile when it is already
present and consistent) rather than a different package manager, so
everyone resolves the same dependency tree.

From the repository root:

```bash
cd mobile
nvm install    # or: nvm use, if you already have 24.20.0
npm ci
npx expo-doctor
```

`expo-doctor` runs Expo's own project health checks (SDK/peer-dependency
consistency, config validity); it must report no issues on a clean install.

## Starting the app

```bash
npx expo start
```

This starts the Metro bundler and prints a QR code plus keyboard shortcuts.
No paid build service, Expo account or EAS project is required for this —
Expo Go (a free app from the Play Store / App Store) loads the JS bundle
directly over the local network or an emulator/simulator's loopback network.

| Target                       | Command                                   | Requirement                                                      |
| ---------------------------- | ----------------------------------------- | ---------------------------------------------------------------- |
| Android (emulator or device) | `npx expo start --android` (or press `a`) | Android Studio emulator, or the Expo Go app on a physical device |
| iOS simulator                | `npx expo start --ios`                    | macOS with Xcode                                                 |
| Web                          | `npx expo start --web`                    | Nothing extra; runs in a browser                                 |

Signed out, the app renders without a running backend and makes no product
request. Signed in, the Feed calls the configured backend; without one it shows
its "Feed unavailable" state with a retry action. It does not print the
configured origin or use contract fixtures as runtime fallback content. To see
real Stories, run the backend (see [`docs/development.md`](../docs/development.md)),
provision an account, sign in, and let the Story worker publish ready Stories.

See "Quality and testing" below for the full set of checks (lint, format,
typecheck, tests) and how to run them without any interactive prompts.

### A note on `npm audit`

A clean `npm ci` currently reports moderate-severity advisories
(`decode-uri-component`, `uuid`) several layers deep inside Expo's own CLI/
config-plugin toolchain (`@expo/cli` → `@expo/config-plugins` → `xcode`/
`query-string`). These affect local build tooling, not the shipped app
bundle, and `npm audit fix --force`'s suggested fix is to downgrade to a
years-old `expo`/`expo-router` release — a regression, not a fix. Re-check
with `npx expo-doctor` and `npm audit` after any dependency bump rather than
force-applying this.

## API base URL

The backend URL is public client configuration, not a secret: it is read
from `process.env.EXPO_PUBLIC_API_BASE_URL` (`src/config/env.ts`). Expo/
Metro inline every `EXPO_PUBLIC_`-prefixed variable into the JS bundle at
build time — treat any value behind that prefix as visible to anyone who
has the app, the same way a URL baked into a mobile binary always is; never
put a credential behind it.

Copy the example and edit it — no source change is needed to point the app
at a different backend:

```bash
cp mobile/.env.example mobile/.env
```

Expo Go loads the **JavaScript bundle** from Metro (LAN, or `npx expo start
--tunnel`); the app then calls the **API** at `EXPO_PUBLIC_API_BASE_URL` on its
own. These are separate connections: a Metro tunnel does not make the backend
reachable. The Compose backend publishes only on `127.0.0.1:8000`, and Django
accepts only the hosts listed in `ALLOWED_HOSTS` (`localhost,127.0.0.1,[::1]` in
`backend/.env.example`).

| Running on                   | `EXPO_PUBLIC_API_BASE_URL`  | What reaches the backend                                                                                                                                                                            |
| ---------------------------- | --------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Web (`expo start --web`)     | `http://localhost:8000`     | Same host. Rendering works; calling the API from the browser does not, because the backend has no CORS configuration (see below)                                                                    |
| Android **emulator**         | `http://10.0.2.2:8000`      | The emulator's alias for the host loopback. Add `10.0.2.2` to `ALLOWED_HOSTS` in `backend/.env`, or use `adb reverse` as for a device and keep `http://127.0.0.1:8000`                              |
| Physical Android (USB)       | `http://127.0.0.1:8000`     | `adb reverse tcp:8000 tcp:8000` forwards the device's port 8000 to the host's loopback, so no LAN exposure or `ALLOWED_HOSTS` change is needed. This is the path used for the recorded native smoke |
| iOS **simulator**            | `http://localhost:8000`     | The simulator shares the host's network namespace (not validated in Phase 3)                                                                                                                        |
| Physical device over the LAN | `http://<host-LAN-IP>:8000` | Deliberate exposure only: publish the backend on that interface with a local, uncommitted Compose override and add exactly that IP to `ALLOWED_HOSTS`. Never use `*` or `0.0.0.0` defaults          |

Browser API access is not configured: there is no CORS middleware, and Phase 3
adds none. The web build compiles and renders (checked in CI), keeps
credentials in memory only, and shows its "unavailable" states against a
cross-origin API; native Android/iOS is the acceptance target.

If unset, `src/config/env.ts` falls back to `http://localhost:8000` (the web/
default case) so the shell still renders with no `.env` file at all.

## Project structure

```text
src/
  api/                fetch transport, normalized errors, DTO decoders, API helpers and provider
  app/                expo-router file-based routes; only thin screens/layouts here
    _layout.tsx       root layout (QueryClientProvider, SessionProvider, safe area, Stack)
    sign-in.tsx       sign-in / restore-error route; resumes a validated pending route
    +not-found.tsx    recoverable state for unknown paths
    (app)/            protected product routes; rendered only for an identified account
      _layout.tsx     session guard + reading stack (initial route: the tabs)
      (tabs)/         the only two tabs
        _layout.tsx   Feed and Saved
        index.tsx     Feed (#48)
        saved.tsx     Saved (#50)
        __tests__/    route tests — see note below
      stories/[storyId]/
        index.tsx     Story details (#49)
        sources.tsx   Story sources (#49)
        pulse.tsx     the Story's Pulse (#93)
      perspectives/
        [perspectiveId].tsx  Perspective details and counterpoints (#99)
  components/         shared components: text, controls, positions, notices and states
  config/
    env.ts            public, build-time-inlined configuration (API base URL)
  dev/                the component gallery, for development only (#167)
  features/           feature screens rendered by the routes (feed, bookmarks, stories)
    feed/             Feed query/chain, Story card, visibility seam (#48)
    stories/          Story detail and source screens, their queries and labels (#49)
    bookmarks/        shared bookmark mutation, Saved list query and screen (#50)
    impressions/      FeedImpression policy, qualifier, session adapter and queue (#51)
    delivery/         the in-memory delivery queue shared by impressions and reading events (#137)
    reading/          reading sessions, their clock and what may be collected (#137)
    opinions/         Opinion list, composer, threads, marks and reports (Phase 4)
    licences/         licence texts of the fonts and icons, and their screen (#166)
    recommendation/   notice, areas and Personalization screens, their copy and writes (#134)
    perspectives/     the Pulse and Perspective screens and queries, Opinion Engine cache helpers (#89, #93, #99)
  navigation/         tab bar, stack, route parsing/hrefs and the external publisher seam
  server-state/       TanStack Query client, account-scoped keys and retry policy
  session/            credential storage, session controller, provider and session UI
  test-utils/         test-only helpers and wire-shaped builders (outside src/app and __tests__)
  theme/              color, spacing, type and touch-target tokens, and font loading
assets/
  brand/              the wordmark outlines, and the SVG source of every image
  fonts/              Newsreader and Inter, each with its licence text
  icons/lucide/       the Lucide icons in use, with their licence text
  images/             app icon, splash and favicon, exported from brand/
```

## Navigation and reading UI

Issue #46 establishes navigation and UI primitives; #48 fills the Feed (see
[Story Feed](#story-feed)), #49 the Story and source screens (see
[Story details and sources](#story-details-and-sources)) and #50 the Saved tab
and bookmark actions (see [Saved and bookmarks](#saved-and-bookmarks)).
Discussion opens from the Story (see [Pulse](#pulse)). No content is
fabricated, and there are no explore, search, audio or sharing affordances.

| Path                    | Screen                  | Access                   | Back                                  |
| ----------------------- | ----------------------- | ------------------------ | ------------------------------------- |
| `/sign-in`              | Sign-in / restore error | Signed out               | —                                     |
| `/`                     | Feed tab                | Authenticated            | Leaves the app (Android)              |
| `/saved`                | Saved tab               | Authenticated            | Feed tab (`backBehavior: firstRoute`) |
| `/stories/{id}`         | Story                   | Authenticated; resumable | Previous screen, else Feed            |
| `/stories/{id}/sources` | Story sources           | Authenticated; resumable | Story if opened from it, else Feed    |
| `/licences`             | Licences                | Authenticated            | Previous screen, else Feed            |
| anything else           | Not found               | Anyone                   | “Go to Feed” action                   |

- **Protection.** All reading routes live in `(app)/`, whose layout renders
  them only for an authenticated session (#45). A signed-out deep link is
  remembered only if it matches `/stories/{id}`, `/stories/{id}/sources`,
  `/stories/{id}/opinions`, `/stories/{id}/pulse` or `/opinions/{id}`;
  external, encoded or malformed targets are dropped and sign-in lands on Feed.
- **Cold back.** `(app)/_layout.tsx` sets `initialRouteName: "(tabs)"` and
  sign-in resumes with `withAnchor`, so a Story opened from a cold deep link or
  after sign-in always has Feed beneath it.
- **Android back** is the stack's `goBack`: Story/source screens pop, Saved
  returns to Feed, and Feed leaves the app. **iOS** uses the native stack
  header back button and edge-swipe gesture on Story/source screens; the tab
  bar has no back history. Both are covered by `src/navigation/__tests__/`.
- **Invalid IDs** (`/stories/abc`, zero, beyond `bigint`) render “This Story
  link is not valid.” with a “Go to Feed” action instead of throwing or
  redirecting.
- **Publisher pages** open through `openPublisherUrl`
  (`src/navigation/external.ts`), which hands a safe HTTP(S) URL to the
  operating system. The in-app route stack is not changed, so returning to
  Pulso resumes the same screen. No WebView, proxy or Authorization header is
  involved (see [Opening a publication](#opening-a-publication)).
- **Sign out** is in the header of both tabs, next to the signed-in username.

### Component conventions

Screens compose `src/components/` and read colors from `useTheme()` in
`src/theme/`; there is no UI framework. Primitives express reading states and
contain no domain rules (for example, `SourceRow` receives already formatted
strings; #49 decides “Published” vs “First seen”).

- **Text** (`AppText`) always scales with the platform text size and never
  truncates; titles and headings are announced as headers. Publication strings
  are passed as children, so they render as plain text.
- **Controls** share `Control`: a target of at least 44×44 (48×48 on Android), the
  pressed and inactive looks, and a focus ring outside the shape. It also turns off
  Android's own square highlight.

| Component                       | Use                                                                                                                              |
| ------------------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| `Button`                        | `primary`, `secondary`, `danger` (the step that deletes) and `link`, with an optional icon. Disabled and busy are announced      |
| `TextField`                     | Label always visible, helper, error and counter. Other props go to the input, so passwords keep autofill, paste and secure entry |
| `OptionGroup`, `Option`         | One choice (radio) or many (checkbox), with an error below                                                                       |
| `ChipGroup`, `Chip`             | The filters of a list, as tabs                                                                                                   |
| `Card`, `SectionHeading`        | One grouped thing; the name of a part of a screen                                                                                |
| `Notice`                        | A message inside a screen that keeps its content: `neutral`, `quiet`, `brand` or `danger`                                        |
| `MenuRow`, `LinkRow`            | A menu destination or action; a link, or a disclosure with `expanded`                                                            |
| `PositionMarker`, `PositionTag` | The shape of a position; shape and name together                                                                                 |
| `SystemTag`                     | Marks text written by the system                                                                                                 |
| `LoadingState`                  | Labelled progress, with skeletons as optional children                                                                           |
| `ErrorState`, `EmptyState`      | Nothing to show: icon, title, text and actions. `info` is the icon when trying again cannot help                                 |
| `ErrorNotice`                   | A failure beside content that is still shown, such as a refresh or the next page                                                 |
| `Skeleton`, `SkeletonCard`      | Still blocks in the shape of what is loading, always inside `LoadingState`                                                       |
| `StatusLabel`                   | A worded status such as “Updating”                                                                                               |

- **Positions.** Names, colors and shapes come only from `components/positions.ts`.
  `name` is the position (“Support”); `does` is what a person does (“Supports”).
- **Errors** of a field are announced when they appear, and are read again as the
  hint of the field.
- **Component gallery.** `EXPO_PUBLIC_GALLERY=1 npx expo start` opens every component
  and state, in light and dark, instead of the app. It is not a route, and a production
  bundle does not contain it.
- Until their Phase 7 issues, the sign-in, composer, report, areas and Opinion filter
  controls still draw their own fields and options.
- **Layout**: `Screen` applies safe-area edges, scrolls so every control stays
  reachable with large text on small screens, and wraps its header action below
  the title. The tab bar grows with the text size instead of clipping labels,
  and the selected tab shows an indicator bar in addition to its color.
- **Theme**: see [Theme](#theme). Stack transitions are disabled when the
  platform's reduce-motion setting is on.
- **Sign-in keyboard**: the form scrolls above the keyboard, “next” on the
  username moves to the password, and “go” on the password submits.

Native screen-reader, large-text and small-screen results are recorded in the
[Phase 3 acceptance record](../docs/acceptance/phase-3-mobile-feed.md).

### Theme

`src/theme/` holds the approved
[Phase 7 tokens](../docs/ux/phase-7/README.md#tokens). `useTheme()` gives the
colors and the type variants of the system's light or dark setting.

- **Color.** Name a role (`textSecondary`, `positionOppose`), never a value. A test
  compares both palettes with the design tables, checks every documented contrast
  pair, and rejects a raw color anywhere else in `src/`.
  - `borderStrong` limits a field or a control. `borderSubtle` is below 3:1 and only
    separates cards and rows.
  - `brandPulse`, the coral dot, is also below 3:1 on light backgrounds. It is
    decorative and always comes with text.
- **Type.** `AppText` takes a variant. `storyTitle` and `cardTitle` are the only ones
  in Newsreader, for the title of a Story. Everything else, including what people
  write, is Inter. Text always follows the system font size. Above 1.3 on Android, titles
  use the font's own line height, because Android 14 would cut them.
- **Spacing and radius.** Spacing is named by value (`spacing[16]`), from 4 to 40.
  Radius is `sm` 6, `md` 12, `lg` 20 and `pill`.
- **Fonts.** `ThemeFonts` loads the five files in `assets/fonts/` behind the splash
  screen, while the session is restored. If one fails, the whole app opens with the
  system font. Each weight is its own family, so a style must not set `fontWeight`.
  Only the weights in use ship: about 1.5 MB, or 0.7 MB compressed.

### Logo, icons and images

- **`Icon`** draws a Lucide icon in 16, 20, 24 or 30 points (`sm` to `xl`), always
  with the same stroke. It is hidden from screen readers unless it gets a `label`;
  inside a control, the control has the name. To add one, copy its shapes from Lucide
  into `assets/icons/lucide/icons.ts`. Emoji and text characters are never icons, and a
  test rejects them.
- **`Logo`** draws the symbol, or the symbol with the wordmark, in the colors of the
  theme.
- **Images.** `assets/images/` holds PNG exports of the SVG files in `assets/brand/`.
  Export the SVG again at 1024 by 1024 (48 for the favicon) instead of editing a PNG.
  - The Android icon uses an adaptive foreground and a monochrome layer. The mark
    stays inside the area that no launcher mask cuts.
  - The splash screen has a light and a dark version, on the canvas color of each
    theme. Android 12 and later show only a circle of 192 dp, so the mark is a little
    smaller there than on iOS.
- **Licences.** `/licences` shows the texts of `src/features/licences/`. See
  [Fonts and icons](../docs/licenses/fonts-and-icons.md) before adding a font or an
  icon set.

## Story Feed

The Feed tab (`src/features/feed/`) lists ready Stories from `GET /api/feed`
for the signed-in account. One Story is one card, however many Articles
support it.

### Card hierarchy

Only persisted factual fields are shown, as plain text, in this order:

1. Topics (labels, omitted when the Story has none);
2. the Story title;
3. the first Summary element and, under a "Context" label, the first Context
   element — each omitted when absent, never replaced with filler;
4. "Latest publication …" from the Story's publication window, or
   "Publication time not available" (Story creation time is never shown as a
   publication time);
5. the published generation's counts, "1 source · 1 article" /
   "2 sources · 3 articles" — distinct publishers, never called verified,
   independent or confirmed;
6. worded labels for "Saved" (the viewer's bookmark) and a non-current state.

Pressing the card opens `/stories/{id}`; "View sources" opens
`/stories/{id}/sources`. There is no media box, image placeholder, Pulse
preview, like count, "why it matters" or timeline. Only a card in For you says
why it is there.

### For you and Latest

A control at the top (#136) switches
between **For you** (default) and **Latest**:

|             | For you                            | Latest           |
| ----------- | ---------------------------------- | ---------------- |
| Request     | `GET /api/feed/for-you`            | `GET /api/feed`  |
| Cache       | `queryKeys.forYou`                 | `queryKeys.feed` |
| Impressions | `FOR_YOU_FEED`                     | `HOME_FEED`      |
| Card        | Also a reason and "Not interested" | Facts only       |

- **Nothing is shared between the modes** but the reader's confirmed bookmarks.
  Each has its own cursor chain, scroll position and feed session. A mode is
  requested when the reader first opens it. After that its list stays mounted and
  covered, where it loads nothing and reports nothing.
- **The last choice lasts for the session.** It lives in the account's cache
  (`forYouState.ts`), so sign-out clears it.
- **Preferences decide first.** An unseen notice opens `/personalization/notice`;
  "Not now" and going back both lead to Latest. A paused account sees Latest and
  "Resume". If the state changed on another device, the server answers 409 and
  the app reads the preferences again.
- **The app never switches modes by itself.** A failed For you says so and offers
  "Try again" and "Show Latest".
- **A new selection replaces the old one.** Every confirmed change of preferences
  drops the loaded For you order and its cursor. The next list starts at the top
  with a new feed session, once the reader is back on the Feed.
- **"Not interested"** hides the card before the server answers and leaves "Undo"
  in its place, so the other cards keep their positions. A failed write brings the
  card back with a message. The Story stays hidden for the session even if a page
  requested earlier still has it; the server leaves it out of later ones. Latest
  does not change.

### Pagination, refresh and the page bound

```mermaid
stateDiagram-v2
    [*] --> loading: first page
    loading --> error: request failed
    error --> loading: Try again
    loading --> empty: 0 Stories, no cursor
    loading --> ready
    ready --> ready: end reached → next page (one request at a time)
    ready --> page_error: next page failed (cards kept)
    page_error --> ready: Try again
    ready --> expired: cursor rejected (invalid_cursor)
    expired --> ready: Restart from the newest Stories
    ready --> ended: next_cursor = null
    ready --> bound: 10 pages retained, more exist
    bound --> ready: Restart from the newest Stories
    ready --> ready: pull-to-refresh succeeded (new chain)
    ready --> refresh_error: pull-to-refresh failed (cards and chain kept)
    refresh_error --> ready: Try refreshing again
```

- **One cursor chain.** The Feed is one account-scoped TanStack infinite query
  (`queryKeys.feed(accountId)`); pages follow `next_cursor` exactly and are
  never re-sorted on the device. Cards are keyed by Story ID, and a Story ID
  repeated by a later or retried page keeps its first slot.
- **Load more** runs from the list's end-reached event. A synchronous guard
  plus `fetchNextPage({ cancelRefetch: false })` turn repeated or simultaneous
  events into one request. A failed page shows a footer retry and does not
  re-fire on further scrolling.
- **Pull-to-refresh** fetches a new first page. Only when it succeeds are any
  in-flight old-chain page requests cancelled (TanStack reverts them, so they
  can never append) and the cache replaced by that single page. A failed
  refresh keeps every card and the old chain, and shows a targeted retry.
- **Automatic refetch** triggers (mount, focus, reconnect) are off: a new chain
  would reorder cards beneath the reader. A refetch that still happens (for
  example an invalidation) re-walks the chain coherently, keeps the cards on
  failure and is not treated as an explicit refresh.
- **Page bound.** At most ten pages are retained (`MAX_FEED_PAGES`). At the
  bound the footer offers "Restart from the newest Stories", which is an
  explicit refresh; pages are never dropped from the middle of the chain.
- **Position.** The Feed stays mounted beneath Story/source screens, so back
  navigation returns to the same list and scroll offset without refetching.

**Ordering and refresh limitations.** Order is the server's immutable
`story_created_desc_v1` (Story creation, newest first), the same for every
account; it is not publication recency or relevance. A cursor chain does not
show Stories created after its first page until the reader refreshes, and a
cursor expires after 24 hours; the next page then reports that the Feed
expired and offers the same restart instead of a retry that cannot succeed. Cards are not updated in place between refreshes.

### Visibility seam

`FeedScreen` accepts an optional, stable `onVisibilityChange` callback. When
present, cell layouts and the scroll viewport feed `FeedVisibilityTracker`
(`visibility.ts`), which reports `{storyId, position, share}` for laid-out
cards: `position` is the zero-based absolute rendered position, and `share`
is visible height divided by the smaller of card and viewport height (so a
card taller than the screen counts as fully visible when it fills it).
Fetching, page receipt, mounting and rendering report nothing; the reports feed
[FeedImpression qualification](#feedimpressions) and nothing else.

## FeedImpressions

A FeedImpression is a **client-reported qualified exposure of a Story card on
the Feed**, in Latest (`HOME_FEED`) or For you (`FOR_YOU_FEED`)
([ADR-0012](../docs/adr/0012-qualified-feed-impressions.md)). It is
not API delivery, fetch, mount, render, click, open, vote, agreement or
verified attention. Saved and Story/source screens never produce one.
`src/features/impressions/` holds the policy, the pure qualifier, the adapter
and the delivery queue.

### Client policy v1

| Value            | v1                                                                                                                                             | Why                                                                                                                                                          |
| ---------------- | ---------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Visible share    | ≥ 50% (exactly 50% qualifies)                                                                                                                  | Visible height ÷ min(card height, viewport height), so a card taller than the screen (long text, large accessibility type) qualifies by filling the viewport |
| Continuous dwell | ≥ 1000 ms (exactly 1000 ms qualifies)                                                                                                          | The common 50%/1 s viewability convention; flings and fast taps into a Story stay below it                                                                   |
| Gate             | Feed route focused **and** app `active`                                                                                                        | Detail, Sources and Saved screens unfocus the Feed; `background` and `inactive` close the gate; any close resets every dwell                                 |
| Once per         | account × `feed_session_id` × Story                                                                                                            | Scrolling away and back, rerenders and detail visits never repeat a Story                                                                                    |
| `policy_version` | 1                                                                                                                                              | Changing a qualification value requires a new version                                                                                                        |
| Queue            | 100 events in memory; overflow drops the new event                                                                                             | Five full batches; never persisted                                                                                                                           |
| Batch            | 20 events                                                                                                                                      | The server's maximum (#43); ≈5 KiB of its 32 KiB limit                                                                                                       |
| Flush            | a full batch at once, otherwise 5 s after the oldest queued event; also best effort when the Feed loses focus or the app leaves the foreground | ≤ 12 requests/min against the server's advisory 60/min                                                                                                       |
| In flight        | one request                                                                                                                                    | No overlapping batches                                                                                                                                       |
| Retry            | network, timeout, 401 (after the session's own replay) and 5xx: 3 retries at 2 s, 4 s, 8 s, then dropped                                       | Rides out short outages well inside the TTL                                                                                                                  |
| 429              | wait `Retry-After` (30 s if absent) without spending retries                                                                                   | Events whose wait passes the TTL expire                                                                                                                      |
| Terminal         | 400/413 and other 4xx drop the batch; per-event `rejected` drops the event                                                                     | Never retried                                                                                                                                                |
| TTL              | 10 minutes from queueing                                                                                                                       | Far inside the server's 24-hour `occurred_at` window                                                                                                         |

**Validation evidence and its limits.** The values were checked against the
#43 server bounds above and with fake-clock tests at every boundary:
49%/50% share, 999/1000 ms, ordinary, tall and large-text card geometry,
rapid scrolling, fast taps, focus and background/inactive transitions, the
5 s and full-batch flushes, the 2/4/8 s retries and their cap, `Retry-After`
inside and beyond the TTL, overflow and expiry. These are unit and
component-level results on Jest; **the issue's native-device validation (real
viewability on Android/iOS, accessibility text sizes, real network
conditions) has not been performed in this change** and remains a manual
acceptance step for #52. If that validation changes a qualification value,
`POLICY_VERSION` must change with it.

### Lifecycle

```mermaid
flowchart LR
    Geometry[Cell layouts + scroll viewport] --> Tracker[FeedVisibilityTracker<br/>visible share, absolute position]
    Tracker --> Qualifier[ExposureQualifier<br/>pure: share ≥ 50% for 1000 ms<br/>while gate open, once per session]
    Gate[Route focus × AppState active] --> Qualifier
    Qualifier -->|qualified| Controller[FeedExposureController<br/>feed_session_id, event UUID, occurred_at]
    Controller -->|enqueue with session epoch| Queue[ImpressionQueue<br/>100 max, TTL 10 min, 1 in flight]
    Queue -->|≤ 20 events| API[POST /api/feed-impressions]
    API -->|accepted / duplicate / rejected| Queue
    Session[SessionController session change] -->|clear queue, timers, in-flight| Queue
```

- **Feed session.** A cryptographically secure v4 UUID (`expo-crypto`; there
  is no `Math.random` fallback — without a secure generator no event is
  produced) starts when the list of a mode mounts and after each
  **successful** explicit refresh or restart. It survives pagination,
  rerenders, detail visits and automatic refetch; a failed refresh keeps it.
  Cold start and account change end it.
- **Events** carry exactly `event_id`, `story_id`, `feed_session_id`,
  `position` (zero-based absolute rendered position when the Story first
  qualified), `surface`, `policy_version: 1` and `occurred_at`
  (the qualifying instant). The payload is frozen when queued, so every retry
  after a lost response resends the same UUIDs and timestamps.
- **Acknowledgements.** `accepted` and `duplicate` are delivered; `rejected`
  (for example `event_conflict`, `story_not_found`) is dropped with a counter;
  an event missing from the response backs off like a retry.
- **Retry ownership.** The queue calls the API directly: no TanStack mutation
  and no transport retry. A 401 is refreshed and replayed once by the shared
  single-flight session refresh underneath.
- **Account boundary.** The queue follows `subscribeSessionChanges`: logout,
  expiry or a new sign-in clears queued events and timers, aborts the in-flight
  request and ignores its late outcome, and the queue rejects events produced
  under an earlier session epoch. Account A's exposures are never sent with
  account B's credentials.
- **Reading never waits.** Rendering, pagination and navigation do not depend
  on delivery; failures stay invisible to the reader (no modal or banner).

### Privacy and limitations

No arbitrary properties, publisher URLs, Article text, device fingerprint,
advertising ID, location, IP/User-Agent capture, click analytics or
third-party analytics SDK. Diagnostics are content-free counters
(`queued`, `acknowledged`, `duplicate`, `rejected` by code, `dropped` by
reason, `requests`) readable from the queue; they carry no event, session or
Story identifiers and are not logged. Delivery is best effort: the queue lives
only in memory, so process death, a force quit or an OS kill while
backgrounded loses queued events, and exposures remain forgeable client
reports. The server keeps accepted rows for 30 days (#43).

## Reading events

What the app reports about reading a Story, for For you only (#137). Collected
only while the account is active and saw the current notice. If the app does not know that, or its answer is out of date, it
collects nothing. The contract is in
[`recommendation.md`](../docs/architecture/recommendation.md#reading-events-128-137).

| Event           | When                                                              | At most                               |
| --------------- | ----------------------------------------------------------------- | ------------------------------------- |
| `STORY_OPENED`  | The Story's facts are on screen, from the Feed, Saved or any link | One for each reading session          |
| `STORY_READ`    | The session ends; carries only a range of time                    | One for each reading session          |
| `SOURCE_OPENED` | The browser took a publication's link                             | One for each publication of a session |

### Reading policy v1

| Value           | v1                                                                                                                                |
| --------------- | --------------------------------------------------------------------------------------------------------------------------------- |
| Reading session | The detail and sources screens of one Story, from the first one shown until the last one closes or the app goes to the background |
| Clock runs      | While one of these screens is focused **and** the app is `active`; the Pulse, Opinions, any other screen and the browser stop it  |
| Idle            | It stops 60 s after the last interaction and continues at the next one. A touch, or coming back to the screen, is an interaction  |
| Ranges          | Under 10 s, 10 to 30 s, 30 to 120 s, 120 s or more. The lower bound is inside the range. Seconds never leave `ReadingTimer`       |
| Delivery        | The limits, retries and expiry of [FeedImpressions](#feedimpressions), in a separate queue with its own counters                  |
| Sent early      | When the Story closes and when the app goes to the background                                                                     |

Going to the background ends the session, because the system may end the app
without telling it. Coming back starts another session. `inactive`, such as a
system dialog, only stops the clock.

### How it is built

- `features/delivery/` holds the queue shared by impressions and reading events.
  Each has its own instance, endpoint and counters.
- `features/reading/timer.ts` and `tracker.ts` are plain classes without React.
  `ReadingArea` wraps the Story and sources screens and tells them what is shown.
- `ReadingCollection` is the one place that stops collection. After every confirmed
  change of preferences, and when the server answers `personalization_paused` or
  `notice_required`, it forgets open sessions and removes queued reading events
  and queued `FOR_YOU_FEED` impressions. `HOME_FEED` impressions stay. After such
  an answer the app also reads the preferences again.
- A sign-out or account change clears the queue and the open sessions.
- Nothing waits for delivery, and a failure is never shown to the reader.

### Limits

- Someone who reads for more than 60 s without touching the screen is counted
  short. This includes people who listen with a screen reader. On the web,
  scrolling with a wheel or the keyboard is not a touch either.
- Queues are only in memory. Events are lost when the system ends the app before
  they are sent.
- The reports are claims of the app. They can be forged, and time on a screen is
  not proof of attention.
- Tests use a fake clock. Touch and background behaviour has not been checked on a
  real device; #142 does that.

## Story details and sources

`/stories/{id}` reads `GET /api/stories/{id}` and `/stories/{id}/sources`
reads the same detail (for its synthesis context and citations) plus
`GET /api/stories/{id}/sources`. Both are account-scoped queries; the screens
own no synthesis logic and render only returned fields, as plain text.

### Factual hierarchy

1. A state notice when not CURRENT (below);
2. Topics as labels, then the Story title;
3. "Summary generated by Pulso from the cited publications · {time}" — the
   synthesis is labelled as system-generated with its generation time, never
   as a publisher or a reporting time;
4. the title's citations and the Story's latest publication time, if any;
5. **Summary** (every SUMMARY element in order, or "This Story has no summary
   text.") and **Context** (CONTEXT elements; the section is omitted when
   there are none), each element followed by its citations;
6. **Mentioned**: Entities as "Organization: …" labels (omitted when empty);
7. **Sources**: "This summary cites N articles from M sources" (the
   generation's counts), "Current sources: …" (current membership, stated
   separately), the link note, and "View current sources".

There is no timeline, key-points section, "why it matters", media or
recommendation explanation. Below the facts, **Opinions from Pulso users** opens
the [Pulse](#pulse); the Story itself shows no Opinions or positions. Topics and Entities are labels, not
positions or Perspectives.

| `content_state` / status | Shown                                                                                                                                                                                                                             |
| ------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| CURRENT                  | The hierarchy above                                                                                                                                                                                                               |
| UPDATING                 | "Updating" label and a notice that newer reporting is being processed and the summary was generated at `{synthesized_at}` from the publications it cites; the earlier synthesis, its citations and current sources stay available |
| PREPARING                | "Preparing" label and notice; no summary, synthesis time or generation count; current sources available (the source list is requested without a synthesis context)                                                                |
| 404 `story_not_found`    | "Story not found" with Go back / Go to Feed                                                                                                                                                                                       |
| 410 `story_unavailable`  | "Story unavailable" with Go back / Go to Feed; no obsolete facts                                                                                                                                                                  |
| Other failure            | "Story unavailable right now" with Try again / Go back                                                                                                                                                                            |

### Provenance

Every TITLE, SUMMARY and CONTEXT element shows "Cited: {publishers}" at once
and expands to its cited publications. Citations come from the detail's
`citations` map, so they resolve without loading any source page, including
Articles beyond the first source page and Articles that have left the Story;
those are marked "No longer among this Story's current sources". A
publication row shows the publisher, the Article title as source text, "By
{byline}" only when present, and "Published {time}" — or, without a
publication time, "First seen by Pulso {time} · publication time not
provided".

### Source list

The source screen lists current-member publications page by page in server
order (`Article.id` ascending), one row per Article, so several Articles from
the same publisher stay separate rows. Prior-generation citations that are not
current members appear above the list under "Cited earlier, no longer
current". A `null` `canonical_url` keeps the row attributed with "Link
unavailable".

A 409 `source_context_changed` on a later page discards every loaded page and
restarts from the first page once, with a notice that the list was reloaded.
If the context changes again before the reader acts, automatic restarts stop
and the footer offers "Reload sources"; pages from different contexts are
never merged and there is no retry loop. Other page failures keep the loaded
rows with a footer retry.

### Opening a publication

"Open publication (external site)" calls `openPublisherUrl`, which re-applies
the decoder's rule (`src/api/urlSafety.ts`: absolute HTTP(S) with a host, no
credentials, whitespace or control characters, no literal
loopback/private/link-local/unspecified or IPv4-mapped address) and hands only
the URL string to the operating system browser. There is no WebView, backend
proxy, header, token or image fetch. The result category is shown instead of
logged: a rejected link says it cannot be opened safely, and a failed hand-off
says so with the same button as retry. Links open the publication's current
address; Pulso keeps no copy of earlier versions. The route stack is
untouched, so returning resumes the same Story or source list with its loaded
pages.

### Manual checks on native targets

Automated tests replace `Linking.openURL`. On each available Android emulator/
device and iOS simulator, with the backend running and a ready Story:

1. Open a Story from the Feed, expand a citation and press "Open publication
   (external site)": the system browser (not an in-app view) shows the
   publisher page.
2. Return with Android back or the iOS app switcher: the same Story screen and
   expanded citation are shown; back then returns to the Feed at its position.
3. Open "View current sources", load a second page, open a publication and
   return: both pages are still listed.
4. With no browser able to handle the link (e.g. an emulator without one), the
   row shows "The publication could not be opened on this device."

Step 2 holds while Pulso's process stays alive. If the operating system kills
Pulso while the browser is in front, the next launch is a cold start: the
session is restored from secure storage but navigation restarts at the Feed
(an accepted v0.4 limitation). Recorded results are in the
[Phase 3 acceptance record](../docs/acceptance/phase-3-mobile-feed.md).

## Saved and bookmarks

Bookmarks are private server state owned by the backend Reading module
(`GET /api/bookmarks`, `PUT`/`DELETE /api/bookmarks/{story_id}`). The device
stores no bookmark list, flag or queue: every "Saved" label and Saved row is
the account's last server response, and a cold start reads Saved again after
the session is restored.

### One mutation for every surface

Feed cards, Story details and Saved rows render the same `BookmarkButton`
over `useBookmark` (`src/features/bookmarks/`). It sends **Save** as an
idempotent `PUT` and **Remove from Saved** as an idempotent `DELETE`; there
is no toggle request and no optimistic state.

- **Per-Story serialization.** Writes are keyed by account and Story. While
  one is pending, that Story's control is busy and disabled on every screen
  (announced through `accessibilityState.busy`/`disabled`, labelled
  "Saving…"/"Removing…"); a tap that arrives before the re-render is refused
  by a synchronous pending check, and the mutation scope queues anything that
  slips past it. Other Stories stay writable.
- **Confirmed state only.** On a 2xx the confirmed state is written into the
  account's Feed pages, in both modes, and Story detail cache (only the page that holds the
  Story changes), the row is dropped from loaded Saved pages on removal, and
  Saved is invalidated so new rows and order come from the server. The Feed
  order never changes.
- **Older reads never undo a confirmed write.** Each confirmed state is
  stamped in the account's cache with a monotonic sequence. A Feed page, Feed
  refresh or Story detail whose request started before that confirmation
  applies the confirmed flag to that Story only; every other Story keeps the
  response's value. A Saved refresh that raced a write is read again.
- **Ambiguous results.** A timeout, network failure, 5xx or broken 2xx body
  may hide a committed write, so the Story detail is read again
  (`viewer.bookmarked`). If the read shows the intended state, the change is
  reported as done because the server confirmed it; otherwise the control
  says "This Story was not saved/removed" or, when the read also fails,
  "Pulso could not confirm whether …". Either way it offers "Try saving
  again"/"Try removing again", which repeats the **same** intended request.
  Repeating is safe: PUT keeps the original `saved_at`, DELETE of an absent
  Bookmark is still 204. Nothing retries on its own and nothing is queued
  offline.
- **Definitive answers.** 429 asks the reader to wait; 400 reports the write
  as not applied; 404/410 on save explain that the Story cannot be saved and
  re-read the detail, which then shows "Story unavailable" instead of
  obsolete facts.
- **Account boundary.** Keys start with the account ID. Every session
  transition removes the leaving account's queries and bookmark mutation
  records; a write that returns after the transition fails as
  `stale_session` and touches no cache; mutations use `networkMode: "always"`
  so none is ever paused and resumed later under another account.

Bookmarking is not a vote, position, "Represents me", popularity signal or
recommendation reward; it creates no FeedImpression and does not alter the
Feed.

### Saved tab

`/saved` is one account-scoped infinite query over the server's Saved cursor
chain (newest save first). Rows are keyed by Story ID; a Story repeated on a
later page keeps its first slot.

| State                      | Shown                                                                          |
| -------------------------- | ------------------------------------------------------------------------------ |
| First load                 | "Loading saved Stories"                                                        |
| First-load failure         | "Saved unavailable" with Try again                                             |
| Empty (incl. last removal) | "No saved Stories" with Refresh                                                |
| AVAILABLE                  | The Feed's Story card, including its "Preparing"/"Updating" label              |
| UNAVAILABLE                | Tombstone: "Unavailable" label, saved time and Remove from Saved; no synthesis |
| Pull-to-refresh            | New chain; replaces the rows only when its first page arrives                  |
| Refresh failure            | Notice above the earlier rows with "Try refreshing again"                      |
| Next page / failure / end  | Footer progress; "Try again" keeping loaded rows; "You have reached the end"   |
| Expired cursor             | "Reload Saved"                                                                 |

An unavailable (archived or emptied) Story stays a tombstone until the reader
removes it; it is never moved to another Story ID, and removing it affects no
other Story. Removing a row keeps the current route and the other rows'
positions; loaded page cursors remain valid because the server's keyset cursor
does not depend on the removed row. Saved rows carry no visibility tracking,
so Saved never reports FeedImpressions.

## API and server-state boundary

`src/api/transport.ts` is the only general HTTP transport. It uses native
`fetch`, accepts approved relative `/api/*` paths, joins them to a validated
origin, applies a 15-second timeout, propagates caller cancellation, handles
empty 204/205 responses and normalizes timeout/network/abort/HTTP/JSON/DTO
failures as `ApiError`. It performs no generic retry. Absolute/foreign paths
are rejected before an Authorization header can reach `fetch`.

Credential hooks expose only access-token lookup, session epoch and one 401
refresh/replay operation, implemented by the session controller (below).
Tokens do not enter URLs, query keys, public Expo variables, diagnostics or
persistent query storage. An authenticated response that returns after its
captured session epoch ended fails as `stale_session` and never reaches a
decoder or cache.

`src/api/decoders.ts` validates the repository contracts in
`../docs/contracts/mobile-feed/`; BigAutoField IDs remain decimal strings and
timestamps/nulls remain their wire values. Invalid server data becomes a
controlled `malformed_dto` failure—there is no fixture or invented-data
fallback. Source navigation additionally rejects non-HTTP(S), credentialed and
literal local/private destinations; a `null` `canonical_url` (a link the server
withheld as unsafe) decodes as an attributable publication without a link.

`@tanstack/react-query` 5.103.1 is the sole server-state cache. Its package
metadata supports React 18/19, including this checkout's React 19.2.3. Every
viewer-decorated query key starts with the decimal-string account ID; identity
change cancels/removes that account prefix. Read queries own at most two
retries for network/timeout, 429 or 5xx failures. Transport owns none; auth owns
one replay; the delivery queues own the retries of impressions and
reading events. Mutations do
not retry: a bookmark write that fails is reconciled by a fresh read and then
repeated only on the reader's request (see
[Saved and bookmarks](#saved-and-bookmarks)). Feed data is bounded to ten in-memory
pages and no query cache is persisted.

## Session and sign-in

Accounts are provisioned locally (there is no registration); see
[backend local account provisioning](../backend/README.md#local-account-provisioning).
The server contract is [ADR-0009](../docs/adr/0009-jwt-mobile-authentication.md):
15-minute access tokens, 14-day non-rotating refresh tokens, blacklisting
logout.

`src/session/controller.ts` owns the whole lifecycle; React reads it through
`SessionProvider`/`useSession` (no Redux/Zustand). `src/session/runtime.ts`
wires one transport to one controller, so product and auth requests share the
same access token, epoch and refresh.

```mermaid
stateDiagram-v2
    [*] --> restoring: app start
    restoring --> signed_out: no stored refresh token
    restoring --> authenticated: refresh + /me succeed
    restoring --> restore_error: offline / 5xx / storage read failure
    restoring --> signed_out: refresh or /me rejected (expired)
    restore_error --> restoring: Try again
    restore_error --> logging_out: Sign out
    signed_out --> signing_in: submit
    signing_in --> authenticated: login + store + /me
    signing_in --> sign_in_error: invalid credentials / unavailable / storage failure
    sign_in_error --> signing_in: submit
    authenticated --> signed_out: terminal refresh rejection (expired)
    authenticated --> logging_out: Sign out
    logging_out --> signed_out: local credentials and cache cleared
```

| Credential    | Native (iOS/Android)                             | Web          |
| ------------- | ------------------------------------------------ | ------------ |
| Refresh token | `expo-secure-store` (`pulso.session.refresh.v1`) | Memory only  |
| Access token  | Memory only                                      | Memory only  |
| Password      | Never stored; cleared from the form on submit    | Never stored |

There is no `AsyncStorage`/`localStorage` fallback: a SecureStore read, write
or delete failure becomes an explicit, retryable state (`credential_*_failed`)
instead of an insecure fallback or an endless spinner. **Web limitation:** a
browser reload loses the session and requires sign-in.

- **Cold restore** reads the refresh token, refreshes, then calls `/me` before
  any protected screen renders. Offline or 5xx keeps the stored token and shows
  a retryable restore screen; a 400/401 refresh (invalid, expired or
  blacklisted) clears it and returns to sign-in.
- **Refresh** is single-flight per session epoch: parallel 401s share one
  `/api/auth/refresh`, each request replays at most once, and a 401 for a token
  that was already replaced reuses the newer token. A repeated 401 after the
  replay is returned to the caller; query retry ignores 401, so there is no
  login loop.
- **Epochs.** Every sign-in, restore, expiry and logout starts a new epoch,
  clears the in-memory tokens and cancels/removes the previous account's query
  prefix before the next account's screens render. Late login, refresh or
  query completions from an older epoch are discarded (`stale_session`); tokens
  from a login superseded mid-flight are revoked best-effort and never stored.
  `subscribeSessionChanges` publishes `{epoch, accountId}` (never credentials)
  for account-scoped delivery such as the future exposure queue.
- **Logout** attempts `/api/auth/logout` and always clears the stored refresh
  token, memory tokens and account cache, even if the network call fails. The
  sign-in screen then states that access issued earlier can stay valid for up
  to 15 minutes, and — if the server could not confirm revocation — that the
  removed refresh credential stays valid until its own expiry. A failed
  SecureStore delete is reported with a retry action.
- **Return routes.** A signed-out deep link is remembered only if it matches a
  validated in-app pattern (`/stories/{id}` or `/stories/{id}/sources`); a
  deliberate logout never carries its screen over to the next account.

Session diagnostics are limited to the state/error codes above; usernames,
passwords and tokens are never logged.

`src/app` is intentionally the only place route files live, matching
`expo-router`'s file-based routing convention: adding a new screen means
adding a file here, ready for future navigation without restructuring.
`expo-router` scans every file under `src/app` as a candidate route except
inside a `__tests__` directory (or files starting with `.`) — a `*.test.tsx`
placed directly in `src/app` becomes a real, navigable, exported route
(e.g. `index.test.tsx` shipping as `/index.test`), not just a Jest file.
Discovered via `npx expo export --platform web` during issue #10's
fresh-checkout walkthrough; keep any future `src/app/**` test alongside
its screen but inside a `__tests__` folder, never a bare sibling file.
Metro's default exclusion list blocks `__tests__` directories, and
`src/navigation/__tests__/route-files.test.ts` fails if a test or non-route
helper appears elsewhere in `src/app`. Verify discovery with:

```bash
npx expo export --platform web --output-dir /tmp/pulso-web
# "Static routes" must match the list in .github/workflows/ci.yml.
```

## Quality and testing

`npm ci` installs every tool below; none require a running backend, an
emulator/simulator, or network access beyond the initial install.

```bash
npm run lint          # ESLint (eslint-config-expo)
npm run format:check  # Prettier, check only
npm run typecheck     # tsc --noEmit
npm run test:ci       # Jest, non-interactive
```

All four exit non-zero on failure and print machine-readable output;
they are this issue's validation gate and the commands CI should reuse.
`npm run format` (no `:check`) applies Prettier's fixes in place.

### Linting and formatting

ESLint uses Expo's own flat config (`eslint-config-expo`), with
`eslint-config-prettier` layered on top so ESLint never fights Prettier
over formatting — ESLint owns code-quality rules, Prettier owns layout.
`.prettierrc.json` only overrides `printWidth` (100, matching the
backend's Ruff `line-length`); everything else is Prettier's default.

### Tests

Jest uses the `jest-expo` preset (jsdom-free, React Native-aware
transforms) with `@testing-library/react-native` for component rendering.
All tests run fully offline. In addition to shell/environment coverage, API
tests exercise origin/path safety, timeout/cancellation, empty responses,
normalized failures and 401 replay; decoder tests consume the repository JSON
contracts; server-state tests prove account isolation, retry ownership and the
page cap. Session tests drive the real transport against a scripted fake of
the auth endpoints (restore, parallel 401, repeated 401, terminal and transient
refresh failures, logout failures, storage failures and account-switch races),
and render the sign-in screen and protected routing with
`expo-router/testing-library`. Navigation tests mount the real route modules
(`src/test-utils/readingApp.tsx`) to cover the two tabs, return routes, cold
and Android back, invalid IDs, not-found and publisher hand-off; component and
theme tests cover roles, states, touch targets, focus, wrapping and contrast.

Impression tests (`src/features/impressions/__tests__/`) use fake clocks and
deterministic promises for the qualifier boundaries (share, dwell, gates, tall
and large-text cards, rapid scrolling, sessions, positions), the queue (bound,
overflow, TTL, batch and timed flush, one in flight, network/5xx retry and cap,
429, partial acknowledgement, identical replay, account races) and the Feed
end to end (mount/prefetch, fast tap, detail and Saved, background, refresh
success/failure, 401 replay, telemetry failure, A-then-B sign-in). Story tests
(`src/features/stories/__tests__/`) cover CURRENT, UPDATING,
PREPARING, 404/410 and retry, synthesis labels and times, element citations
without paging, prior-generation citations, repeated publishers, withheld
links, optional byline/date/Context/Entities, source pagination, one 409
restart and the explicit reload after a second change, browser failure, the
URL-only hand-off and context preservation on return. Feed tests
(`src/features/feed/__tests__/`) drive the real route tree against
a scripted `/api/feed` to cover card content and missing fields, first
load/error/empty, next page/end, repeated end-reached, page and refresh
failures, stale page responses after refresh, duplicate IDs, the page bound
and restart, navigation IDs, position on return, account isolation, and that
no image or FeedImpression request exists; hook tests cover simultaneous
load-more calls and refresh generations.

The original bootstrap tests still verify:

- `src/app/(app)/(tabs)/__tests__/index.test.tsx` renders the signed-in Feed
  from the feed endpoint and its sign-out action.
  `@testing-library/react-native`'s `render` is asynchronous (`await
render(...)`) as of v14; a call site that forgets `await` fails with a
  clear "`render` function has not been called" error rather than a silent
  false pass, which is exactly how this was caught while writing the test.
- `src/config/env.test.ts` re-evaluates `src/config/env.ts` with
  `EXPO_PUBLIC_API_BASE_URL` unset and set (via `jest.resetModules()` +
  `require`, since the module reads `process.env` once at import time),
  asserting both the documented `localhost:8000` fallback and that an
  explicit value is honored — the "public-configuration validation
  coverage" scope item.

`npm test` runs Jest in local/watch mode (interactive); `npm run test:ci`
(`jest --ci --watchAll=false`) is the non-interactive form for scripts and
CI — it terminates on its own regardless of terminal type and fails when no
test is collected (there is no `--passWithNoTests`). `npx jest --listTests`
lists every collected suite.

Bookmark tests (`src/features/bookmarks/__tests__/`) cover save/remove from
each surface reflected everywhere, rapid taps, the busy state, server
rejection, lost responses reconciled by re-reading, unconfirmed writes and
their explicit repeat, Saved pagination/refresh/footer/empty states,
PREPARING/UPDATING rows, tombstone removal, restart, two accounts and a write
that returns after an account switch. `src/test-utils/readingServer.ts` is
their stateful scripted API.

The integration suite (`src/integration/__tests__/readingLoop.test.tsx`, #52)
runs the whole loop through the mocked HTTP boundary — sign in, Feed, detail,
a citation's publisher hand-off, sources, save, Saved, token expiry and
refresh during removal, a prior-generation citation, exposure delivery failure
and retry, logout and account switch — using
[`reading-loop.json`](../docs/contracts/mobile-feed/README.md), which the
backend produces from the recorded Story corpus. `recommendationLoop.test.tsx`
does the same for the notice, For you and its controls with
[`recommendation-loop.json`](../docs/contracts/recommendation/README.md).

CI also runs `npx expo export --platform web` and fails if the exported route
set differs from the Phase 3 routes (see the mobile job in
`.github/workflows/ci.yml`).

### Proving failures are caught

Not part of the committed suite — this is what was actually run once to
confirm the tooling fails loudly:

```bash
# A deliberate type error:
echo 'const n: number = "not a number"; export default n;' > src/config/_probe.ts
npm run typecheck   # exits 2
rm src/config/_probe.ts

# A deliberate failing assertion:
printf 'test("x", () => { expect(true).toBe(false); });' > src/config/_probe.test.ts
npx jest _probe     # exits 1
rm src/config/_probe.test.ts
```

## Opinion Core API boundary

The existing native-fetch client exposes Opinion lists and single reads,
participation, replies, representation, report contracts and display name
updates. Route paths contain validated resource IDs, and only opaque cursors,
page sizes and the position enum go in list query parameters. Bodies, tokens
and request IDs do not enter the query cache keys.

Query and mutation keys are account-prefixed. Use `opinionWriteOptions` for
a resource's mutation key: it serializes writes to that target, disables
automatic retry and does not queue commands for a later connection.
Generate a request ID with `newOpinionRequestId` once per creation intent and
reuse it on an explicit retry after an unconfirmed result. The preflight
text check mirrors the Unicode and line limits; the backend is authoritative.

Decoders and the test-only fake server use the Opinion Core fixtures. Report
contracts are available to callers before the server-side moderation routes
land in #63. This boundary does not enable new screens or offline data.

## Opinion Engine API boundary

`pulse(storyId)`, `perspective(perspectiveId)` and
`perspectiveMembers(perspectiveId, { cursor, limit })` read the Phase 5
routes (#89). Their decoders are strict:

- unknown enum values, missing members, numeric or zero-padded IDs and
  malformed timestamps are rejected;
- the four Pulse positions must come in fixed order, with counts adding up to
  `participant_count`;
- percentages must be all `null` or sum to 100, as `percentages_shown` says;
- representatives and member pages may only hold published Opinions, which
  are decoded with the Phase 4 Opinion decoder.

The decoders follow the full contract, `perspectives` included (#98).

`classifyEngineReadFailure` (in `src/features/perspectives/engineCache.ts`)
maps read errors to typed results: `perspective_not_found`,
`perspective_changed`, `generation_changed`, `story_unavailable`,
`story_not_found`, `invalid_cursor`, `session_changed`, or `unavailable` for
anything else. Reads use the Phase 4 retry policy; there is no polling.

Query keys `pulse`, `perspective` and `perspectiveMembers` are
account-prefixed, so a sign-out or account switch clears them with the rest of
the account. Own publish, edit and delete invalidate the Story's Pulse
(`invalidateStoryPulse`). On 409 `generation_changed`,
`resetMembersOnGenerationChange` drops every retained member page, so the list
restarts from the first page. The tests import the wire examples straight from
`docs/contracts/opinion-engine/`, as the Opinion Core ones do, so no copy can
drift from the docs.

## Recommendation API boundary

The client reads and writes the Phase 6 contracts (#130). The
[personalization screens](#personalization), [For you](#for-you-and-latest) and
[reading events](#reading-events) use them.

| Function                                                            | Request                                                            |
| ------------------------------------------------------------------- | ------------------------------------------------------------------ |
| `forYou({ cursor, limit })`                                         | `GET /api/feed/for-you`                                            |
| `recommendationPreferences()`                                       | `GET /api/recommendation/preferences`                              |
| `updateRecommendationPreferences({ state, areas, notice_version })` | `PATCH /api/recommendation/preferences` with only the given fields |
| `resetRecommendation()`                                             | `POST /api/recommendation/reset`                                   |
| `dismissStory(storyId)`, `undoDismissal(storyId)`                   | `PUT` and `DELETE /api/recommendation/dismissals/{id}`             |
| `reportReadingEvents(events)`                                       | `POST /api/reading-events`                                         |

The decoders are strict:

- an unknown ordering, reason, area or preference state is rejected, as is a
  missing member;
- `area` is present only with `INTEREST_AREA`;
- every card of a personalized page has a reason, and no card has one otherwise;
- chosen areas are distinct and part of `available_areas`.

`decodeFeedPage` still accepts only `story_created_desc_v1`, so a For you page can
never enter the Latest cache.

`classifyRecommendationFailure` (in `src/features/recommendation/failures.ts`)
maps errors to `notice_required`, `personalization_paused`, `invalid_cursor`,
`story_not_found`, `session_changed`, or `unavailable` for anything else. The
4xx outcomes are not retried automatically.

The keys `forYou`, `recommendationPreferences`, `recommendationWrite` and
`dismissalWrite` are account-prefixed, so a sign-out or account switch clears
them. The tests import the wire examples straight from
`docs/contracts/recommendation/`.

## Personalization

`src/features/recommendation/` holds the notice, the choice of areas and the
Personalization screen (#134). A button in the Feed header opens it.

| Route                     | What the reader can do                                                                                             |
| ------------------------- | ------------------------------------------------------------------------------------------------------------------ |
| `/personalization/notice` | Read the notice. **Continue** acknowledges it and offers areas; **Not now** opens the Feed and stores nothing      |
| `/personalization/areas`  | Choose zero to eight areas. `?from=first-use` shows Continue and Skip with equal weight; otherwise Save and Cancel |
| `/personalization`        | See the areas, pause or resume, reset after a confirmation, and read the notice again                              |

Rules:

- **The server decides.** Preferences are read once for each session. The screens
  show a new state only after the server confirmed it. After a failed write they
  read it again, because the write may still have arrived. The reader's draft of
  areas is kept.
- **Writes run one at a time** for each account, never retry by themselves and are
  dropped when the session changes. A confirmed write discards the For you order.
- **Areas need the notice.** Opening `/personalization/areas` before it was
  acknowledged leads to the notice.
- **`NOTICE_VERSION` in `copy.ts` is the version whose text the app has.** The app
  sends that number, never the one the server asks for. When the server requires
  another version, the app asks the reader to update and offers the Feed.
  Otherwise an old app would record that someone read a text it never showed.

A test compares the notice and the control texts with `docs/ux/README.md`. When a
change in what is stored changes the notice, update that file, `copy.ts`,
`NOTICE_VERSION` and the server's `RECOMMENDATION_NOTICE_VERSION` together.

The data licence section arrives with the ranking model (#139).

## Pulse

From the factual Story, **Opinions from Pulso users** opens the Pulse at
`/stories/{id}/pulse` (#93); the Story itself does not fetch discussion data.
Back returns to the Story, and a cold deep link has Feed beneath it. The
screen renders from one Pulse query (no per-Perspective requests) and reads
the private participation only for the composer label.

| State                             | What the reader sees                                                                                                                                            |
| --------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Always                            | The disclosure, the participant count and the four position counts, announced as one summary.                                                                   |
| 10 or more participants           | Percentages beside the counts, from the server; never computed on the device.                                                                                   |
| Fewer than 10 participants        | Counts only and “Percentages appear once 10 people take part.”                                                                                                  |
| Perspectives                      | Key terms with “System label · not written by a person”, “N Opinions”, one representative quote, any counterpoint. Without terms, the heading is “Perspective”. |
| Opinions outside a Perspective    | “N Opinions not in a Perspective” and a link to the Phase 4 list on that position (`?position=`).                                                               |
| `UPDATING`                        | “Updating Perspectives…” above the previous Perspectives.                                                                                                       |
| No Perspectives / no participants | “No Perspectives yet. They appear when at least 3 Opinions make a similar point.” and “0 participants”.                                                         |
| Viewer                            | “Your Opinion is in this Perspective.” on the server-named Perspective; “Give my Opinion” or “Edit my Opinion”.                                                 |
| Failure, 404/410, invalid link    | Retry; the Story not found/unavailable screen; “This Story link is not valid.”                                                                                  |

The representative quote is the Opinion row in its `quote` variant: author,
position and argument only, without time, represents-me counts, replies,
marks or report controls. The Pulse refetches on refocus and on
pull-to-refresh, and an own publish, edit or delete invalidates it; it never
polls, also while `UPDATING`. A failed refresh keeps the earlier figures.

## Perspective

Each Perspective on the Pulse has an **Open Perspective** link to
`/perspectives/{id}` (#99). Back returns to the Pulse, and a cold deep link
has Feed beneath it. The screen renders from one Perspective query plus member
pages; it never reads an Opinion one by one.

| State                        | What the reader sees                                                                                                                                                                                             |
| ---------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Header                       | Key terms with “System label · not written by a person” (announced as a system label), the position, “Grouped by Pulso from N Opinions”.                                                                         |
| Representatives              | Up to 3 Phase 4 Opinion rows: Represents me, report, edit/delete for the author and the replies link, exactly as on the Phase 4 list.                                                                            |
| Members                      | Every eligible member, paginated in server order (similarity to the group). A 409 `generation_changed` on a later page silently restarts from the first page.                                                    |
| Counterpoint                 | A card, “A view on the same point from people who {oppose / support / partly agree}”, with key terms and size; it announces the position it opens. No counterpoint: no card and no placeholder.                  |
| Counterpoint of              | Links to other Perspectives whose counterpoint this one is. The current server rule links in pairs, so the card covers it and no row shows.                                                                      |
| `UPDATING`                   | “Updating Perspectives…” above the previous details.                                                                                                                                                             |
| Viewer                       | “Your Opinion is in this Perspective.” when the server says so.                                                                                                                                                  |
| `perspective_changed`        | “This Perspective changed as new Opinions arrived.” with “Back to the Pulse” when the device knows the Story (from the Pulse or a Perspective it already read), else “Go to Feed”. No earlier details are shown. |
| Not found, archived, failure | “Perspective not found”; the Story unavailable screen (410); a retry. A failed refresh keeps the earlier details.                                                                                                |

Opening a counterpoint pushes a new screen, so back returns to the first
Perspective with its loaded pages and scroll position. Reads run on open and
on pull-to-refresh, which reloads the details and restarts the members; there
is no polling. Confirmed marks and reports update the same Opinion in the
representatives and the member pages (`applyConfirmedOpinion`).

## Discussion

The Pulse links to `/stories/{id}/opinions`, optionally with
`?position=SUPPORT|OPPOSE|PARTIAL|UNDECIDED` to open on that filter (anything
else opens on All).
Each position filter keeps an independent account-scoped chain, in server
order. The active chain holds at most ten pages and is not implicitly
refetched. A failed refresh preserves the loaded pages.

| State                                  | What the reader sees                                                                         |
| -------------------------------------- | -------------------------------------------------------------------------------------------- |
| First load or failure                  | An announced loading label, or an error with Retry.                                          |
| An empty filter                        | No Opinions yet, with a suggestion to try another position.                                  |
| Published or tombstoned Opinions       | Plain argument text and read-only counts, or the deletion/removal label and any reply count. |
| Loading the next page or a failed page | An announced loading label, or an explicit pagination retry.                                 |
| Cursor expired or page cap reached     | Reload Opinions to restart from the first page.                                              |
| Story no longer available              | The existing Story not found/unavailable screen and back actions.                            |

The composition and thread destinations activate only when their routes
ship (#65 and #66); the present route does not render controls that would
navigate to a missing screen. The private banner can show the viewer's
position or a removal notice. Sign-out clears the account's list and banner.

## Opinion composer

Open a Story's Opinions, then pick **Give my Opinion** or **Edit**. One
Opinion declares one Position on the Story; deleting it withdraws that
Position and does not remove other people's replies. Moderated content can
be deleted but not edited. Set a public display name before publishing if
the profile has none. Returning from the name form keeps the text and
position in memory; leaving the composer asks before discarding changes.
Changing accounts discards the draft.

Publication and editing validate the normalized argument with the server's
code-point and line-break rules. Writes are scoped to one account and Story,
never optimistic and never queued offline. Pulso re-reads your participation
if the result is unclear. It shows **Try again** with the same request ID
for an unconfirmed publication; it never retries a write by itself. For an
edit conflict, reload the latest revision before submitting again. The
native airplane-mode and two-account acceptance pass is tracked in #68.

## Opinion threads and replies

Open an Opinion's reply count to read the conversation oldest first.
Replies are flat plain text; they do not declare a Position and cannot
receive a “Represents me” mark. Published replies remain visible beneath
a deleted or removed Opinion, but only a published Opinion accepts new
replies. You can still edit a visible reply you wrote under a tombstone.
If a Story becomes unavailable while open, the app hides the conversation;
your own previously loaded replies can still be withdrawn.

The thread retains at most ten pages. Pull to refresh to start a fresh
cursor snapshot. A confirmed new reply joins a complete list; if there
are older pages left to read, **Load newer replies** keeps that cursor
chain intact and offers to refresh after it ends. A lost write response
is reconciled against a bounded fresh snapshot using the author's private
request UUID and matching reply body. A manual retry reuses the same request;
the app never queues or automatically replays a write. Drafts and cached
reply state are discarded when the account changes.

## Represents me and reporting

Use **Represents me** on another person's published Opinion to mark that its
argument represents your view. This does not change your Position or the
order of Opinions. The count is public; who marked and whether their mark
predates an edit are private. An outdated mark can be kept or replaced with
**Mark again**, which confirms removal before adding the current mark.

Use the options menu to report someone else's Opinion or reply. Choose a
reason and submit; only you and authorized moderators can see the report.
You can change the reason while the report is open. A resolved report keeps
its recorded reason. Your own content uses the same menu for editing and
deletion. Marks and reports update the screen only after confirmation.
