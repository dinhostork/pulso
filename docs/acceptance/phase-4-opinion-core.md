# Phase 4 acceptance: Opinion Core

Backend baseline: `e7efc4b` (Phase 4 feature merge), plus the acceptance changes
in this branch. Run on a disposable PostgreSQL/Redis stack on the Nitro.
No production deployment or load-testing claim is made.

## Automated loop

`test_complete_discussion_loop` uses the repository corpus with the actual
Story pipeline, then exercises real authenticated HTTP, staff moderation,
account erasure and the integrity command. It compares the generated
wire payload with `discussion-loop.json`. The mobile integration test
renders the outdated mark, two public tombstones, the surviving reply
and the private removed notice using that artifact.

## Invariant review

| Invariant | Evidence |
| --- | --- |
| One active Position per account/Story; no standalone position write | `test_complete_discussion_loop`; unique Position and live-Opinion constraints; publish, revision edit and withdrawal. |
| Replies are flat and contribute no Position or Perspective | `test_complete_discussion_loop`; `Reply.opinion` FK; no parent-reply API. |
| Represents me is not a vote and does not change order or Position | `test_complete_discussion_loop`; `representation.py`; creation/ID sorts in `discussion_read.py`; screen-reader hint test. |
| Public authorship is a chosen name, never the login | `test_replies_api.py`; author-only request UUID and display-name serializers; `test_profile.py`. |
| Reports are private and moderation is reversible without exposing erased text | `test_complete_discussion_loop`; `test_reports_api.py`; public tombstones and private author participation. |
| Account erasure is atomic and preserves replies by other authors | `test_erasure.py`; `test_account_delete_command.py`; final HTTP read and integrity check in the discussion loop. |
| Factual/reading scope and account isolation remain separate from discussion | Phase 3 reading loop and budget suites; `useOpinionWrite.test.tsx`, `useReplyWrite.test.tsx` and `ReportSheet.test.tsx` cover late writes after account changes. |

## Device matrix

The physical Android requirement is distinct from an emulator or automated
React Native tests. Test on the local API, with two temporary accounts and
no real content. iOS: not run (no iOS device or simulator was used).

| Physical Android step | Result |
| --- | --- |
| Launch Pulso against local HTTP and sign in | Pass: Moto G17, Android 15, Expo Go 57.0.9 over USB. SDK 58 refused this SDK 57 project; replaced it with the official SDK 57 APK with operator approval. |
| Open discussion, set a display name and publish SUPPORT | Pass: HTTP profile PATCH 200 and publish POST 201; the list displayed the public name, published argument and own-Opinion indicator. |
| Switch accounts with an unsent reply draft | Passed: wrote an unsent reply on the Moto, left the thread to sign out, signed in as the other local account and reopened the thread. The reply field was empty, and the database contained no row for the unsent draft. |
| Switch accounts with a pending reply response | Passed: the local proxy held the HTTP 201 response after the server committed. Logout HTTP 205 completed before the held response was released. After signing in as the other account and reopening the thread, no draft or retry from the old session was shown. Exactly one server-side reply was stored. |
| Reply, edit, and withdrawal | Passed: the second account posted a reply after the display-name round trip, edited it, then confirmed deletion. Four other replies stayed visible. |
| Opinion edit and re-mark | Passed: the author changed wording and position from SUPPORT to PARTIAL. The other account saw the outdated indicator, used Mark again, and the stored mark moved to revision 2 after the confirmed clear/set sequence. |
| Report and moderation | Passed: the other account sent a private report on the Moto. A local operator removed the Opinion through the moderation command; the Moto showed a removed tombstone and four existing replies, with new replies closed. Restoration brought the edited text and the same replies back. The report resolved with its snapshot cleared. |
| Author deletion | Passed: the author confirmed deletion in the app; the list showed a tombstone. The second account still saw the four replies in the thread under that tombstone. The database showed the Position withdrawn and four published replies intact; the integrity command reported no violations. |
| Airplane mode during publish and reply | Passed for offline submission and explicit retry on the Moto G17 with the API reached over Wi-Fi. For each action, airplane mode was on and Android had no Wi-Fi address at submission; the app kept its draft and offered Try again. Restored Wi-Fi, retried and verified exactly one published Opinion and one published reply in PostgreSQL. This did not simulate cutting off a response after the server had committed; the separate backend-timeout and automated reconciliation checks cover ambiguous results. |
| TalkBack on composer, reply list and Represents me | Represents me passed on Moto G17: the device operator confirmed that TalkBack announced “Selecionado”, the Represents me button label, the English hint and the double-tap instruction. The reply field also passed: TalkBack announced its editable-text role and double-tap instruction. The composer Support option also passed: the device operator confirmed the label and checked-state announcement. |
| Small and large Android font scale | Pass for reachability on the thread at 0.85× and 1.60×: after navigating back from Feed at each size, the thread title, editable reply field and Send reply action were reachable. Restored the original scale. This was not a visual-fidelity review of all screens. |
| iOS | Not run; no iOS device or simulator used. |

## Explicit coverage limits

- Native checks used an active fictional Story and selected published, removed,
  restored and deleted states. The native run did not repeat every cursor reset,
  pagination limit, 404/410/429 response, forbidden write, edit conflict,
  duplicate-report reason update, or the owner's private removed-body view.
  Those cases are covered by the Opinion HTTP and mobile suites.
- The native airplane-mode check turned radios off before selecting Send or
  Publish. A separate backend failure test covered requests awaiting a
  response, including an old session's late response. No claim is made about
  the exact instant the radio is toggled after a write reaches the server.
- Account deletion was exercised through the real operator command in the
  automated HTTP loop, not through a native account-delete screen (none exists).
- iOS was not run. No visual-fidelity or production acceptance is claimed.

## Quality gates

| Gate | Result |
| --- | --- |
| Backend suite on PostgreSQL | 1,293 passed; 7 deselected by default markers. Includes the unchanged Phase 3 reading loop and budget coverage. |
| Real Celery / Redis smoke | 5 passed with a separate worker. |
| Ruff, Django system checks, migration drift | Passed. |
| Mobile Jest | 440 passed, including the four server-fixture render states. |
| ESLint, Prettier, TypeScript, web export route check | Passed. |
| Expo Doctor | 20/21 with the Nitro's existing installation; seven local Expo packages were behind the versions pinned in the lockfile, including Expo 57.0.25 versus 57.0.34. The GitHub Actions mobile job passed the Expo project health check after a lockfile-only install (CI run 47097765941). The discrepancy is local to the Nitro's existing installation. |
