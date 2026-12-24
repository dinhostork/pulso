// Test-only wire examples, imported from the docs so they cannot drift: never runtime data.
import dismissal from "../../../docs/contracts/recommendation/dismissal.json";
import errors from "../../../docs/contracts/recommendation/errors.json";
import forYouLastPage from "../../../docs/contracts/recommendation/for-you-last-page.json";
import forYouNoSignals from "../../../docs/contracts/recommendation/for-you-no-signals.json";
import forYouOther from "../../../docs/contracts/recommendation/for-you-viewer-b.json";
import forYou from "../../../docs/contracts/recommendation/for-you.json";
import preferencesDefault from "../../../docs/contracts/recommendation/preferences-default.json";
import preferencesPaused from "../../../docs/contracts/recommendation/preferences-paused.json";
import preferences from "../../../docs/contracts/recommendation/preferences.json";
import readingEvents from "../../../docs/contracts/recommendation/reading-events.json";

export const recommendationFixtures = {
  dismissal,
  errors,
  forYou,
  forYouLastPage,
  forYouNoSignals,
  forYouOther,
  preferences,
  preferencesDefault,
  preferencesPaused,
  readingEvents,
};
