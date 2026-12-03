import { Link, type Href } from "expo-router";
import { StyleSheet, View } from "react-native";

import type { Opinion, PositionValue } from "@/api/types";
import { AppText } from "@/components/AppText";
import { countLabel, formatRelativeTime } from "@/features/stories/format";
import { MIN_TOUCH_TARGET, radius, spacing, useTheme } from "@/theme";

export const POSITION_LABELS: Record<PositionValue, string> = {
  SUPPORT: "Supports",
  OPPOSE: "Opposes",
  PARTIAL: "Partly supports",
  UNDECIDED: "Undecided",
};

const TOMBSTONES = {
  DELETED: "This Opinion was deleted.",
  REMOVED: "This Opinion was removed for breaking the community rules.",
} as const;

export function OpinionCard({
  opinion,
  replyHref,
  now,
}: {
  opinion: Opinion;
  replyHref?: Href;
  now?: number;
}) {
  const { colors } = useTheme();
  const replies = countLabel(opinion.reply_count, "reply", "replies");
  const meta =
    opinion.state === "PUBLISHED"
      ? {
          name: opinion.author.display_name ?? "Pulso member",
          position: POSITION_LABELS[opinion.position],
          time: formatRelativeTime(opinion.created_at, now),
          edited: opinion.edited_at !== null,
        }
      : null;
  return (
    <View
      style={[styles.card, { backgroundColor: colors.surface, borderColor: colors.border }]}
      testID={`opinion-${opinion.id}`}
    >
      {opinion.state === "PUBLISHED" && meta ? (
        <>
          <View
            accessible
            accessibilityLabel={`${meta.name}, ${meta.position.toLowerCase()}, ${meta.time}${meta.edited ? ", edited" : ""}: ${opinion.body}`}
            style={styles.content}
          >
            <View style={styles.metadata}>
              <AppText variant="label">{meta.name}</AppText>
              <AppText variant="caption" style={[styles.badge, { borderColor: colors.border }]}>
                {meta.position}
              </AppText>
            </View>
            <AppText tone="muted" variant="caption">
              {meta.time}
              {meta.edited ? " · Edited" : ""}
            </AppText>
            <AppText>{opinion.body}</AppText>
          </View>
          <AppText tone="muted" variant="caption">
            {opinion.represents_count === 1
              ? "1 says this represents them"
              : `${opinion.represents_count} say this represents them`}
          </AppText>
        </>
      ) : opinion.state !== "PUBLISHED" ? (
        <AppText accessibilityLabel={TOMBSTONES[opinion.state]} tone="muted">
          {TOMBSTONES[opinion.state]}
        </AppText>
      ) : null}
      {replyHref ? (
        <Link
          href={replyHref}
          accessibilityLabel={replies}
          style={[styles.link, { color: colors.accent }]}
        >
          {replies}
        </Link>
      ) : (
        <AppText tone="muted" variant="caption">
          {replies}
        </AppText>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  card: { padding: spacing.md, borderWidth: 1, borderRadius: radius.md, gap: spacing.sm },
  content: { gap: spacing.sm },
  metadata: { flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: spacing.sm },
  badge: {
    borderWidth: 1,
    borderRadius: radius.sm,
    paddingHorizontal: spacing.sm,
    paddingVertical: 2,
  },
  link: {
    minHeight: MIN_TOUCH_TARGET,
    minWidth: MIN_TOUCH_TARGET,
    alignSelf: "flex-start",
    paddingVertical: spacing.sm,
    textDecorationLine: "underline",
  },
});
