import { useEffect, useRef } from "react";
import { AccessibilityInfo, Platform, StyleSheet, View } from "react-native";

import type { StoryCard as StoryCardData, StoryRecommendation } from "@/api/types";
import { AppText } from "@/components/AppText";
import { Button } from "@/components/Button";
import {
  DISMISSED_TEXT,
  NOT_DISMISSED_TEXT,
  NOT_UNDONE_TEXT,
  reasonText,
} from "@/features/recommendation/copy";
import type { DismissalPhase } from "@/features/recommendation/forYouState";
import { useDismissal } from "@/features/recommendation/useDismissal";
import { radius, spacing, useTheme } from "@/theme";

import { StoryCard } from "./StoryCard";

/**
 * A For you card: the ordinary Story card with its reason and "Not
 * interested". A dismissed card leaves a short text with "Undo" in its place.
 */
export function ForYouCard({
  accountId,
  story,
  recommendation,
  phase,
  onOpen,
  onOpenSources,
}: {
  accountId: string;
  story: StoryCardData;
  recommendation: StoryRecommendation | null;
  phase: DismissalPhase | undefined;
  onOpen: (storyId: string) => void;
  onOpenSources: (storyId: string) => void;
}) {
  const { colors } = useTheme();
  const { dismiss, undo } = useDismissal(accountId, story.id);
  if (phase !== undefined && phase !== "not_dismissed") {
    return (
      <View
        style={[styles.dismissed, { borderColor: colors.borderSubtle }]}
        testID={`for-you-dismissed-${story.id}`}
      >
        <DismissedText justNow={phase === "dismissing"} />
        {phase === "not_undone" ? <Failure text={NOT_UNDONE_TEXT} /> : null}
        <Button
          busy={phase === "dismissing" || phase === "undoing"}
          hint="Shows the Story again"
          label="Undo"
          onPress={undo}
          testID={`for-you-undo-${story.id}`}
          variant="secondary"
        />
      </View>
    );
  }
  return (
    <View style={styles.card}>
      <StoryCard
        accountId={accountId}
        onDismiss={dismiss}
        onOpen={onOpen}
        onOpenSources={onOpenSources}
        reason={recommendation === null ? undefined : reasonText(recommendation)}
        story={story}
        testIDPrefix="for-you"
      />
      {phase === "not_dismissed" ? <Failure text={NOT_DISMISSED_TEXT} /> : null}
    </View>
  );
}

/**
 * The button that had the screen reader's focus is gone. Without a new place,
 * the focus falls on "Not interested" of the next card, one tap away from
 * hiding another Story; here the next item is "Undo". The focus also reads the
 * text, so only the web, where the focus stays, needs a live region.
 */
function DismissedText({ justNow }: { justNow: boolean }) {
  const text = useRef<View>(null);
  const takesFocus = useRef(justNow && Platform.OS !== "web");
  useEffect(() => {
    if (!takesFocus.current) return;
    const frame = requestAnimationFrame(() => {
      takesFocus.current = false;
      if (text.current) AccessibilityInfo.sendAccessibilityEvent(text.current, "focus");
    });
    return () => cancelAnimationFrame(frame);
  }, []);
  return (
    <View accessibilityLiveRegion={Platform.OS === "web" ? "polite" : "none"} accessible ref={text}>
      <AppText>{DISMISSED_TEXT}</AppText>
    </View>
  );
}

function Failure({ text }: { text: string }) {
  return (
    <AppText accessibilityLiveRegion="assertive" accessibilityRole="alert" tone="danger">
      {text}
    </AppText>
  );
}

const styles = StyleSheet.create({
  card: { gap: spacing[4] },
  dismissed: {
    alignItems: "flex-start",
    borderRadius: radius.md,
    borderWidth: 1,
    gap: spacing[8],
    padding: spacing[8],
  },
});
