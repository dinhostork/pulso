import { StyleSheet, View } from "react-native";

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
        style={[styles.dismissed, { borderColor: colors.border }]}
        testID={`for-you-dismissed-${story.id}`}
      >
        <AppText accessibilityLiveRegion="polite">{DISMISSED_TEXT}</AppText>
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

function Failure({ text }: { text: string }) {
  return (
    <AppText accessibilityLiveRegion="assertive" accessibilityRole="alert" tone="danger">
      {text}
    </AppText>
  );
}

const styles = StyleSheet.create({
  card: { gap: spacing.xs },
  dismissed: {
    alignItems: "flex-start",
    borderRadius: radius.md,
    borderWidth: 1,
    gap: spacing.sm,
    padding: spacing.sm,
  },
});
