import { memo, useState } from "react";
import { Pressable, StyleSheet, View } from "react-native";

import type { StoryCard as StoryCardData } from "@/api/types";
import { AppText } from "@/components/AppText";
import { Button } from "@/components/Button";
import { StatusLabel } from "@/components/StatusState";
import { BookmarkButton } from "@/features/bookmarks/BookmarkButton";
import { countLabel, storyPublicationLabel } from "@/features/stories/format";
import { radius, spacing, useTheme } from "@/theme";

/**
 * One Story, however many Articles support it. Only persisted factual fields
 * are shown, as plain text: Topics, title, the first Summary and Context
 * elements, the publication window and the generation's source/article
 * counts. A missing field is left out or stated as missing, never filled in.
 * Both Feed modes and Saved render the same card; `testIDPrefix` keeps their
 * IDs apart while all of them stay mounted.
 */
export const StoryCard = memo(function StoryCard({
  accountId,
  story,
  onOpen,
  onOpenSources,
  testIDPrefix = "story",
  reason,
  onDismiss,
}: {
  accountId: string;
  story: StoryCardData;
  onOpen: (storyId: string) => void;
  onOpenSources: (storyId: string) => void;
  testIDPrefix?: string;
  /** Why this For you card is there. Latest and Saved give none. */
  reason?: string;
  /** "Not interested", offered in For you only. */
  onDismiss?: (storyId: string) => void;
}) {
  const { colors } = useTheme();
  const [focused, setFocused] = useState(false);
  const summary = story.elements.find((element) => element.kind === "SUMMARY");
  const context = story.elements.find((element) => element.kind === "CONTEXT");
  const publication = storyPublicationLabel(story);
  const topics = story.topics.map((topic) => topic.label).join(" · ");
  return (
    <View
      style={[styles.card, { backgroundColor: colors.bgSurface, borderColor: colors.borderSubtle }]}
      testID={`${testIDPrefix}-card-${story.id}`}
    >
      <Pressable
        accessibilityHint="Opens the Story details"
        accessibilityRole="button"
        onBlur={() => setFocused(false)}
        onFocus={() => setFocused(true)}
        onPress={() => onOpen(story.id)}
        style={({ pressed }) => [
          styles.body,
          pressed && styles.pressed,
          focused && { borderColor: colors.brandPrimary, borderWidth: 2 },
        ]}
        testID={`${testIDPrefix}-open-${story.id}`}
      >
        {reason ? (
          <AppText testID={`${testIDPrefix}-reason-${story.id}`} tone="secondary" variant="caption">
            {reason}
          </AppText>
        ) : null}
        {topics ? (
          <AppText accessibilityLabel={`Topics: ${topics}`} tone="secondary" variant="caption">
            {topics}
          </AppText>
        ) : null}
        <AppText variant="cardTitle">{story.title}</AppText>
        {summary ? <AppText>{summary.text}</AppText> : null}
        {context ? (
          <View style={styles.context}>
            <AppText tone="secondary" variant="caption">
              Context
            </AppText>
            <AppText>{context.text}</AppText>
          </View>
        ) : null}
        <AppText tone="secondary" variant="caption">
          {publication ?? "Publication time not available"}
        </AppText>
        {story.content_state !== "PREPARING" ? (
          <AppText tone="secondary" variant="caption">
            {countLabel(story.source_count, "source", "sources")} ·{" "}
            {countLabel(story.article_count, "article", "articles")}
          </AppText>
        ) : null}
        {story.content_state !== "CURRENT" || story.viewer.bookmarked ? (
          <View style={styles.labels}>
            {story.content_state === "UPDATING" ? <StatusLabel label="Updating" /> : null}
            {story.content_state === "PREPARING" ? <StatusLabel label="Preparing" /> : null}
            {story.viewer.bookmarked ? <StatusLabel label="Saved" /> : null}
          </View>
        ) : null}
      </Pressable>
      <View style={styles.actions}>
        <Button
          hint="Lists the publications behind this Story"
          label="View sources"
          onPress={() => onOpenSources(story.id)}
          testID={`${testIDPrefix}-sources-${story.id}`}
          variant="link"
        />
        <BookmarkButton
          accountId={accountId}
          bookmarked={story.viewer.bookmarked}
          storyId={story.id}
          testID={`${testIDPrefix}-bookmark-${story.id}`}
          variant="link"
        />
        {onDismiss ? (
          <Button
            hint="Hides this Story and shows fewer like it"
            label="Not interested"
            onPress={() => onDismiss(story.id)}
            testID={`${testIDPrefix}-dismiss-${story.id}`}
            variant="link"
          />
        ) : null}
      </View>
    </View>
  );
});

const styles = StyleSheet.create({
  card: {
    borderRadius: radius.md,
    borderWidth: StyleSheet.hairlineWidth,
    padding: spacing[8],
    gap: spacing[4],
  },
  body: {
    gap: spacing[4],
    padding: spacing[8],
    borderRadius: radius.sm,
    borderWidth: 2,
    borderColor: "transparent",
  },
  pressed: { opacity: 0.7 },
  context: { gap: 2 },
  labels: { flexDirection: "row", flexWrap: "wrap", gap: spacing[4] },
  // In line with the text of `body`: its padding and its border.
  actions: {
    flexDirection: "row",
    flexWrap: "wrap",
    columnGap: spacing[16],
    paddingHorizontal: spacing[8] + 2,
    rowGap: spacing[8],
  },
});
