# Fonts and icons

The [Phase 7 boards](../ux/phase-7/README.md) and the app use these works. The app
shows every notice and full text at `/licences`, also without a network.

| Work | Use | Licence | Copyright notice |
| --- | --- | --- | --- |
| Newsreader | Story titles | SIL Open Font License 1.1 | Copyright 2020 The Newsreader Project Authors (<http://github.com/productiontype/Newsreader>) |
| Inter | Interface and what people write | SIL Open Font License 1.1 | Copyright 2020 The Inter Project Authors (<https://github.com/rsms/inter>) |
| Space Grotesk | Wordmark, as outlines | SIL Open Font License 1.1 | Copyright 2020 The Space Grotesk Project Authors (<https://github.com/floriankarsten/space-grotesk>) |
| Lucide | Icons | ISC; the icons that come from Feather are MIT | Copyright (c) 2026 Lucide Icons and Contributors; Copyright (c) 2013-present Cole Bemis |
| Material Symbols | Not used by any screen; `expo-router` puts it in the Android build | Apache License 2.0 | Copyright 2026 Google LLC (from the font file; the licence file has no notice) |

Checked on 2026-12-26 in the licence files of the packages used to draw the boards:
`@fontsource-variable/newsreader` 6.0.0, `@fontsource-variable/inter` 6.0.0,
`@fontsource/space-grotesk` 6.0.0 and Lucide 1.96.0. The font files in the app are the
complete, unmodified ones of `@expo-google-fonts/newsreader` 0.4.1 (weight 600) and
`@expo-google-fonts/inter` 0.4.3 (400, 500, 600 and 700), with the same notices.

**Where the files are.** In `mobile/assets/`, each with its licence text beside it:
`fonts/newsreader`, `fonts/inter`, `brand/space-grotesk` (only the licence: the
wordmark is outlines) and `icons/lucide`. Material Symbols comes from the npm package
`@expo-google-fonts/material-symbols` 0.4.x, a dependency of `expo-symbols`.

**To add a font or an icon set:** put the files and the licence text in their own
folder under `mobile/assets/`, add the text to
`mobile/src/features/licences/texts.ts`, the entry to `works.ts` and a row here. A
test fails if any of these is missing. It reads `mobile/assets/` only, so a font that
a new package brings has to be looked for in the output of `npx expo export`.

**What the licences ask for.** The OFL allows use inside an app, including a
commercial one. The fonts cannot be sold on their own, and each copy keeps its
notice and licence. ISC and MIT ask for the notice and the licence text to stay with
the copies, and Apache 2.0 asks for a copy of the licence, so the app shows them on its
Licences screen. This is a technical reading,
not legal advice.
