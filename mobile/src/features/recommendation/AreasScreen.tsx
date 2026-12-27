import { Redirect, useLocalSearchParams, useRouter } from "expo-router";
import { useState } from "react";
import { Pressable, StyleSheet, View } from "react-native";

import type { InterestArea, RecommendationPreferences } from "@/api/types";
import { AppText } from "@/components/AppText";
import { Button } from "@/components/Button";
import { Icon } from "@/components/Icon";
import { Screen } from "@/components/Screen";
import { useStayDuringWrite } from "@/features/opinions/form";
import { FEED_HREF, PERSONALIZATION_NOTICE_HREF } from "@/navigation/routes";
import { MIN_TOUCH_TARGET, radius, spacing, useTheme } from "@/theme";

import { AREA_LABELS } from "./copy";
import { EDGES, PreferencesGate, WriteFailure } from "./PreferencesGate";
import { noticeStatus, usePreferenceWrite } from "./usePreferences";

function AreaOption({
  area,
  checked,
  disabled,
  onToggle,
}: {
  area: InterestArea;
  checked: boolean;
  disabled: boolean;
  onToggle: () => void;
}) {
  const { colors } = useTheme();
  const [focused, setFocused] = useState(false);
  return (
    <Pressable
      accessibilityRole="checkbox"
      accessibilityLabel={AREA_LABELS[area]}
      accessibilityState={{ checked, disabled }}
      disabled={disabled}
      onBlur={() => setFocused(false)}
      onFocus={() => setFocused(true)}
      onPress={onToggle}
      style={[
        styles.option,
        { borderColor: focused || checked ? colors.brandPrimary : colors.borderStrong },
      ]}
    >
      <Icon
        color={checked ? "brandPrimary" : "borderStrong"}
        name={checked ? "square-check-big" : "square"}
      />
      <AppText style={styles.optionText}>{AREA_LABELS[area]}</AppText>
    </Pressable>
  );
}

function Areas({
  accountId,
  preferences,
  firstUse,
}: {
  accountId: string;
  preferences: RecommendationPreferences;
  firstUse: boolean;
}) {
  const router = useRouter();
  // The draft belongs to the reader: a failed save or a new read never resets it.
  const [draft, setDraft] = useState<ReadonlySet<InterestArea>>(() => new Set(preferences.areas));
  const { update, pending, failed, clearFailure } = usePreferenceWrite(accountId);
  const navigateAfterWrite = useStayDuringWrite(pending);
  const areas = preferences.available_areas.filter((area) => draft.has(area));

  function leave() {
    if (firstUse || !router.canGoBack()) router.dismissTo(FEED_HREF);
    else router.back();
  }
  function toggle(area: InterestArea) {
    clearFailure();
    const next = new Set(draft);
    if (!next.delete(area)) next.add(area);
    setDraft(next);
  }
  async function save() {
    if (await update({ areas })) navigateAfterWrite(leave);
  }

  return (
    <Screen title="Choose your areas" edges={[...EDGES]}>
      <AppText>
        Choose any number, or none. They change only the order of For you, and you can change them
        at any time.
      </AppText>
      <View accessibilityLabel="Interest areas" style={styles.options}>
        {preferences.available_areas.map((area) => (
          <AreaOption
            key={area}
            area={area}
            checked={draft.has(area)}
            disabled={pending}
            onToggle={() => toggle(area)}
          />
        ))}
      </View>
      <WriteFailure failed={failed} />
      {/* On first use both buttons look the same: skipping is as valid as choosing. */}
      <Button
        label={failed ? "Try again" : firstUse ? "Continue" : "Save areas"}
        onPress={() => void save()}
        busy={pending}
        variant={firstUse ? "secondary" : "primary"}
        stretch
      />
      <Button
        label={firstUse ? "Skip" : "Cancel"}
        onPress={leave}
        disabled={pending}
        variant="secondary"
        stretch
      />
    </Screen>
  );
}

/** Choose zero to eight areas, only after the notice explained what they are for. */
export function AreasScreen() {
  const firstUse = useLocalSearchParams<{ from?: string }>().from === "first-use";
  return (
    <PreferencesGate>
      {(accountId, preferences) =>
        noticeStatus(preferences) === "seen" ? (
          <Areas accountId={accountId} preferences={preferences} firstUse={firstUse} />
        ) : (
          <Redirect href={PERSONALIZATION_NOTICE_HREF} />
        )
      }
    </PreferencesGate>
  );
}

const styles = StyleSheet.create({
  options: { gap: spacing[4] },
  option: {
    minHeight: MIN_TOUCH_TARGET,
    flexDirection: "row",
    alignItems: "center",
    gap: spacing[8],
    paddingHorizontal: spacing[8],
    paddingVertical: spacing[4],
    borderWidth: 2,
    borderRadius: radius.md,
  },
  optionText: { flexShrink: 1 },
});
