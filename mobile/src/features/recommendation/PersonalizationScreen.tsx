import { useRouter } from "expo-router";
import { useState } from "react";
import { Modal, StyleSheet, View } from "react-native";

import type { RecommendationPreferences } from "@/api/types";
import { AppText } from "@/components/AppText";
import { Button } from "@/components/Button";
import { Screen } from "@/components/Screen";
import { SectionHeading } from "@/components/SectionHeading";
import { personalizationAreasHref, PERSONALIZATION_NOTICE_HREF } from "@/navigation/routes";
import { spacing } from "@/theme";

import {
  AREA_LABELS,
  PAUSE_TEXT,
  RESET_TEXT,
  RESET_WHILE_PAUSED_TEXT,
  UPDATE_APP_TEXT,
} from "./copy";
import { DataLicences } from "./DataLicences";
import { NoticeText } from "./NoticeText";
import { EDGES, PreferencesGate, WriteFailure } from "./PreferencesGate";
import { noticeStatus, usePreferenceWrite } from "./usePreferences";

function ResetDialog({
  accountId,
  paused,
  close,
}: {
  accountId: string;
  paused: boolean;
  close: (confirmed: boolean) => void;
}) {
  const { reset, pending, failed } = usePreferenceWrite(accountId);
  const cancel = () => {
    if (!pending) close(false);
  };
  return (
    <Modal visible animationType="none" presentationStyle="pageSheet" onRequestClose={cancel}>
      <View style={styles.fill} accessibilityViewIsModal>
        <Screen title="Reset recommendations?">
          <AppText>{RESET_TEXT}</AppText>
          {paused ? <AppText>{RESET_WHILE_PAUSED_TEXT}</AppText> : null}
          <WriteFailure failed={failed} />
          <Button
            label={failed ? "Try again" : "Reset now"}
            onPress={() => void reset().then((confirmed) => confirmed && close(true))}
            busy={pending}
            stretch
          />
          <Button label="Cancel" onPress={cancel} disabled={pending} variant="secondary" stretch />
        </Screen>
      </View>
    </Modal>
  );
}

function Personalization({
  accountId,
  preferences,
}: {
  accountId: string;
  preferences: RecommendationPreferences;
}) {
  const router = useRouter();
  const [resetting, setResetting] = useState(false);
  const [resetDone, setResetDone] = useState(false);
  const { update, pending, failed } = usePreferenceWrite(accountId);
  const paused = preferences.state === "PAUSED";
  const notice = noticeStatus(preferences);

  async function changeState() {
    setResetDone(false);
    const confirmed = await update({ state: paused ? "ACTIVE" : "PAUSED" });
    // Nothing is recorded after resuming until the current notice was read.
    if (confirmed && paused && notice === "required") router.push(PERSONALIZATION_NOTICE_HREF);
  }

  return (
    <Screen title="Personalization" edges={[...EDGES]}>
      {notice === "seen" ? (
        <View style={styles.section}>
          <SectionHeading>Your areas</SectionHeading>
          <AppText testID="chosen-areas">
            {preferences.areas.length
              ? preferences.areas.map((area) => AREA_LABELS[area]).join(", ")
              : "No areas chosen."}
          </AppText>
          <Button
            label="Change areas"
            onPress={() => router.push(personalizationAreasHref())}
            disabled={pending}
            variant="secondary"
          />
        </View>
      ) : notice === "required" ? (
        <View style={styles.section}>
          <AppText>
            For you has not started. Read how it works first; until then, Pulso records nothing
            about your reading.
          </AppText>
          <Button
            label="Read how For you works"
            onPress={() => router.push(PERSONALIZATION_NOTICE_HREF)}
            disabled={pending}
          />
        </View>
      ) : (
        <AppText>{UPDATE_APP_TEXT}</AppText>
      )}

      <View style={styles.section}>
        <SectionHeading>{paused ? "Resume" : "Pause"}</SectionHeading>
        <AppText accessibilityLiveRegion="polite" testID="personalization-state">
          {paused
            ? "Personalization is paused."
            : notice === "seen"
              ? "Personalization is on."
              : "Personalization has not started."}
        </AppText>
        <AppText tone="secondary">{PAUSE_TEXT}</AppText>
        <WriteFailure failed={failed} />
        <Button
          label={paused ? "Resume personalization" : "Pause personalization"}
          onPress={() => void changeState()}
          busy={pending}
          variant="secondary"
        />
      </View>

      <View style={styles.section}>
        <SectionHeading>Reset</SectionHeading>
        <AppText tone="secondary">{RESET_TEXT}</AppText>
        {resetDone ? (
          <AppText accessibilityLiveRegion="polite">Your recommendations were reset.</AppText>
        ) : null}
        <Button
          label="Reset recommendations"
          hint="Asks for confirmation"
          onPress={() => {
            setResetDone(false);
            setResetting(true);
          }}
          disabled={pending}
          variant="secondary"
        />
      </View>

      {notice === "seen" ? (
        <View style={styles.section}>
          <AppText variant="screenTitle">How For you works</AppText>
          <NoticeText />
        </View>
      ) : null}

      <DataLicences />
      {resetting ? (
        <ResetDialog
          accountId={accountId}
          paused={paused}
          close={(confirmed) => {
            setResetting(false);
            setResetDone(confirmed);
          }}
        />
      ) : null}
    </Screen>
  );
}

/** Areas, pause, reset, the notice text and data licences, always showing the confirmed state. */
export function PersonalizationScreen() {
  return (
    <PreferencesGate>
      {(accountId, preferences) => (
        <Personalization accountId={accountId} preferences={preferences} />
      )}
    </PreferencesGate>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  section: { gap: spacing[8] },
});
