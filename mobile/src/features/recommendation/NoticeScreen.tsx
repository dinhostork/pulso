import { useRouter } from "expo-router";

import type { RecommendationPreferences } from "@/api/types";
import { AppText } from "@/components/AppText";
import { Button } from "@/components/Button";
import { Screen } from "@/components/Screen";
import { useStayDuringWrite } from "@/features/opinions/form";
import { FEED_HREF, personalizationAreasHref } from "@/navigation/routes";

import { NOTICE_VERSION, UPDATE_APP_TEXT } from "./copy";
import { NoticeText } from "./NoticeText";
import { EDGES, PreferencesGate, WriteFailure } from "./PreferencesGate";
import { noticeStatus, usePreferenceWrite } from "./usePreferences";

function Notice({
  accountId,
  preferences,
}: {
  accountId: string;
  preferences: RecommendationPreferences;
}) {
  const router = useRouter();
  const { update, pending, failed } = usePreferenceWrite(accountId);
  const leave = useStayDuringWrite(pending);
  const status = noticeStatus(preferences);
  const showFeed = () => router.dismissTo(FEED_HREF);

  async function acknowledge() {
    // The version of the text on screen, never the one the server asks for.
    if (!(await update({ notice_version: NOTICE_VERSION }))) return;
    leave(() =>
      preferences.areas.length ? showFeed() : router.replace(personalizationAreasHref("first-use")),
    );
  }

  if (status === "app_outdated")
    return (
      <Screen title="How For you works" edges={[...EDGES]}>
        <AppText>{UPDATE_APP_TEXT}</AppText>
        <Button label="Show Latest" onPress={showFeed} stretch />
      </Screen>
    );
  return (
    <Screen title="How For you works" edges={[...EDGES]}>
      <NoticeText />
      <WriteFailure failed={failed} />
      {status === "required" || pending ? (
        <>
          <Button
            label={failed ? "Try again" : "Continue"}
            onPress={() => void acknowledge()}
            busy={pending}
            stretch
          />
          <Button
            label="Not now"
            hint="Opens Latest and stores nothing"
            onPress={showFeed}
            disabled={pending}
            variant="secondary"
            stretch
          />
        </>
      ) : (
        <Button
          label="Done"
          onPress={() => (router.canGoBack() ? router.back() : showFeed())}
          stretch
        />
      )}
    </Screen>
  );
}

/** The personalization notice. "Not now" leads to the Feed and writes nothing. */
export function NoticeScreen() {
  return (
    <PreferencesGate>
      {(accountId, preferences) => <Notice accountId={accountId} preferences={preferences} />}
    </PreferencesGate>
  );
}
