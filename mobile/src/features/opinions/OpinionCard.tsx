import { Link, useRouter, type Href } from "expo-router";
import { StyleSheet, View } from "react-native";

import type { Opinion, PositionValue } from "@/api/types";
import { AppText } from "@/components/AppText";
import { countLabel, formatRelativeTime } from "@/features/stories/format";
import { storyOpinionComposeHref } from "@/navigation/routes";
import { MIN_TOUCH_TARGET, radius, spacing, useTheme } from "@/theme";

import { ContentActions } from "./ContentActions";
import { RepresentsMeButton } from "./RepresentsMeButton";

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
  controls,
  variant = "row",
}: {
  opinion: Opinion;
  replyHref?: Href;
  now?: number;
  controls?: { accountId: string; refresh: () => Promise<unknown> };
  /**
   * `quote` is the Pulse's representative quote: the same author, position and
   * argument, without time, counts, replies, marks or report controls.
   */
  variant?: "row" | "quote";
}) {
  const { colors, typography } = useTheme();
  if (variant === "quote") return <OpinionQuote opinion={opinion} />;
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
      style={[styles.card, { backgroundColor: colors.bgSurface, borderColor: colors.borderSubtle }]}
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
              <AppText
                variant="caption"
                style={[styles.badge, { borderColor: colors.borderSubtle }]}
              >
                {meta.position}
              </AppText>
            </View>
            <AppText tone="secondary" variant="caption">
              {meta.time}
              {meta.edited ? " · Edited" : ""}
            </AppText>
            <AppText>{opinion.body}</AppText>
          </View>
          <AppText tone="secondary" variant="caption">
            {opinion.represents_count === 1
              ? "1 says this represents them"
              : `${opinion.represents_count} say this represents them`}
          </AppText>
        </>
      ) : opinion.state !== "PUBLISHED" ? (
        <AppText accessibilityLabel={TOMBSTONES[opinion.state]} tone="secondary">
          {TOMBSTONES[opinion.state]}
        </AppText>
      ) : null}
      {controls ? <OpinionActions opinion={opinion} {...controls} /> : null}
      {replyHref ? (
        <Link
          href={replyHref}
          accessibilityLabel={replies}
          style={[styles.link, typography.label, { color: colors.brandPrimary }]}
        >
          {replies}
        </Link>
      ) : (
        <AppText tone="secondary" variant="caption">
          {replies}
        </AppText>
      )}
    </View>
  );
}

function OpinionQuote({ opinion }: { opinion: Opinion }) {
  const { colors } = useTheme();
  if (opinion.state !== "PUBLISHED") return null;
  const name = opinion.author.display_name ?? "Pulso member";
  const position = POSITION_LABELS[opinion.position];
  return (
    <View
      accessible
      accessibilityLabel={`Quote from ${name}, ${position.toLowerCase()}: ${opinion.body}`}
      style={[styles.quote, { borderColor: colors.borderSubtle }]}
      testID={`opinion-quote-${opinion.id}`}
    >
      <AppText>“{opinion.body}”</AppText>
      <View style={styles.metadata}>
        <AppText variant="label">{name}</AppText>
        <AppText variant="caption" style={[styles.badge, { borderColor: colors.borderSubtle }]}>
          {position}
        </AppText>
      </View>
    </View>
  );
}

function OpinionActions({
  opinion,
  accountId,
  refresh,
}: {
  opinion: Opinion;
  accountId: string;
  refresh: () => Promise<unknown>;
}) {
  const router = useRouter();
  const own = opinion.viewer.is_author;
  return (
    <>
      {opinion.state === "PUBLISHED" ? (
        <RepresentsMeButton accountId={accountId} opinion={opinion} refresh={refresh} />
      ) : null}
      <ContentActions
        kind="opinion"
        onEdit={
          own && opinion.state === "PUBLISHED"
            ? () => router.push(storyOpinionComposeHref(opinion.story_id))
            : undefined
        }
        onDelete={
          own && opinion.state !== "DELETED"
            ? () => router.push(storyOpinionComposeHref(opinion.story_id, "delete"))
            : undefined
        }
        report={
          !own && opinion.state === "PUBLISHED"
            ? {
                target: {
                  kind: "opinion",
                  id: opinion.id,
                  story_id: opinion.story_id,
                  reported: opinion.viewer.reported,
                },
                refresh,
              }
            : undefined
        }
      />
    </>
  );
}

const styles = StyleSheet.create({
  card: { padding: spacing[16], borderWidth: 1, borderRadius: radius.md, gap: spacing[8] },
  content: { gap: spacing[8] },
  quote: { gap: spacing[4], borderLeftWidth: 3, paddingLeft: spacing[8] },
  metadata: { flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: spacing[8] },
  badge: {
    borderWidth: 1,
    borderRadius: radius.sm,
    paddingHorizontal: spacing[8],
    paddingVertical: 2,
  },
  link: {
    minHeight: MIN_TOUCH_TARGET,
    minWidth: MIN_TOUCH_TARGET,
    alignSelf: "flex-start",
    paddingVertical: spacing[8],
    textDecorationLine: "underline",
  },
});
