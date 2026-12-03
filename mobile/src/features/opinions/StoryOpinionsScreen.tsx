import { useRouter, useSitemap, type SitemapType } from "expo-router";
import { useState, type ReactNode } from "react";
import { FlatList, Pressable, StyleSheet, View } from "react-native";

import { ApiError } from "@/api/errors";
import type { Participation, PositionValue } from "@/api/types";
import { AppText } from "@/components/AppText";
import { Button } from "@/components/Button";
import { Screen } from "@/components/Screen";
import { EmptyState, ErrorState, LoadingState } from "@/components/StatusState";
import { InvalidStoryLink, StoryLoadError } from "@/features/stories/StoryScreens";
import { opinionHref, parseStoryId, storyOpinionComposeHref } from "@/navigation/routes";
import { useAccountId } from "@/session/SessionProvider";
import { MIN_TOUCH_TARGET, radius, spacing, useTheme } from "@/theme";

import { OpinionCard, POSITION_LABELS } from "./OpinionCard";
import { useStoryOpinions, useStoryParticipation } from "./useStoryOpinions";

const EDGES = ["bottom", "left", "right"] as const;
const FILTERS: { label: string; value: PositionValue | null }[] = [
  { label: "All", value: null },
  { label: "Support", value: "SUPPORT" },
  { label: "Oppose", value: "OPPOSE" },
  { label: "Partly", value: "PARTIAL" },
  { label: "Still forming a view", value: "UNDECIDED" },
];

function hasRoute(node: SitemapType | null, pattern: RegExp): boolean {
  if (node === null) return false;
  const href = typeof node.href === "string" ? node.href.replace(/\/\([^/]+\)/g, "") : null;
  return (
    (!node.isInternal && href !== null && pattern.test(href)) ||
    node.children.some((child) => hasRoute(child, pattern))
  );
}

function PositionFilters({
  value,
  onChange,
}: {
  value: PositionValue | null;
  onChange: (next: PositionValue | null) => void;
}) {
  const { colors } = useTheme();
  const [focused, setFocused] = useState<string | null>(null);
  return (
    <View
      accessibilityLabel="Filter Opinions by position"
      accessibilityRole="tablist"
      style={styles.filters}
    >
      {FILTERS.map((filter) => {
        const selected = filter.value === value;
        return (
          <Pressable
            key={filter.label}
            accessibilityRole="tab"
            accessibilityState={{ selected }}
            onPress={() => onChange(filter.value)}
            onFocus={() => setFocused(filter.label)}
            onBlur={() => setFocused(null)}
            style={({ pressed }) => [
              styles.chip,
              {
                borderColor:
                  focused === filter.label
                    ? colors.focus
                    : selected
                      ? colors.accent
                      : colors.border,
              },
              selected && { backgroundColor: colors.accent },
              pressed && styles.pressed,
            ]}
          >
            <AppText variant="label" style={selected ? { color: colors.onAccent } : undefined}>
              {filter.label}
            </AppText>
          </Pressable>
        );
      })}
    </View>
  );
}

function ParticipationBanner({
  value,
  onCompose,
}: {
  value?: Participation;
  onCompose?: () => void;
}) {
  const { colors } = useTheme();
  if (!value?.story_available) return null;
  const opinion = value.opinion;
  if (opinion?.state === "REMOVED") {
    const reason = "moderation" in opinion ? opinion.moderation.reason : null;
    return (
      <View style={[styles.banner, { borderColor: colors.border }]}>
        <AppText variant="label">Your Opinion was removed.</AppText>
        {reason ? <AppText>Reason: {reason.replace(/_/g, " ")}</AppText> : null}
        <AppText tone="muted">Delete to post again.</AppText>
      </View>
    );
  }
  if (opinion?.state === "PUBLISHED") {
    return (
      <View style={[styles.banner, { borderColor: colors.border }]}>
        <AppText variant="label">Your Opinion · {POSITION_LABELS[opinion.position]}</AppText>
        {onCompose ? <Button label="Edit" onPress={onCompose} variant="secondary" /> : null}
      </View>
    );
  }
  if (!onCompose || (!value.can_publish && value.blocked_reason !== "display_name_required"))
    return null;
  return <Button label="Give my Opinion" onPress={onCompose} variant="secondary" />;
}

function DiscussionPanel({
  accountId,
  storyId,
  position,
  header,
  threadReady,
  refreshParticipation,
}: {
  accountId: string;
  storyId: string;
  position: PositionValue | null;
  header: ReactNode;
  threadReady: boolean;
  refreshParticipation: () => void;
}) {
  const data = useStoryOpinions(accountId, storyId, position);
  const { colors } = useTheme();
  const { query, refreshError, pageStatus } = data;
  const reload = async () => {
    if (await data.refresh()) refreshParticipation();
  };
  const gone = [refreshError, query.error].find(
    (error) => error instanceof ApiError && (error.status === 404 || error.status === 410),
  );
  if (gone)
    return (
      <Screen edges={[...EDGES]}>
        <StoryLoadError error={gone} onRetry={() => void reload()} />
      </Screen>
    );
  if (query.data === undefined) {
    return (
      <Screen edges={[...EDGES]}>
        {header}
        {query.isError ? (
          <ErrorState
            title="Opinions unavailable right now"
            message="Could not load Opinions. Check your connection and try again."
            primary={{ label: "Try again", onPress: () => void query.refetch() }}
          />
        ) : (
          <LoadingState label="Loading Opinions" />
        )}
      </Screen>
    );
  }
  const footer =
    pageStatus === "loading" ? (
      <LoadingState label="Loading more Opinions" />
    ) : pageStatus === "expired" || pageStatus === "bound" ? (
      <ErrorState
        message={
          pageStatus === "expired"
            ? "This list has expired. Reload to see the current Opinions."
            : "You reached the limit for this list."
        }
        primary={{ label: "Reload Opinions", onPress: () => void reload() }}
      />
    ) : pageStatus === "error" ? (
      <ErrorState
        message="Could not load more Opinions."
        primary={{ label: "Retry more Opinions", onPress: () => data.loadMore(true) }}
      />
    ) : pageStatus === "idle" ? (
      <Button label="Load more Opinions" onPress={() => data.loadMore()} variant="secondary" />
    ) : data.items.length ? (
      <AppText tone="muted">You’ve reached the end of the Opinions.</AppText>
    ) : null;
  return (
    <Screen edges={[...EDGES]} scroll={false}>
      <FlatList
        testID="story-opinions-list"
        data={data.items}
        keyExtractor={(item) => item.id}
        renderItem={({ item }) => (
          <OpinionCard opinion={item} replyHref={threadReady ? opinionHref(item.id) : undefined} />
        )}
        ItemSeparatorComponent={() => <View style={styles.separator} />}
        ListHeaderComponent={
          <View style={styles.listEdge}>
            {header}
            {refreshError ? (
              <ErrorState
                message="Could not refresh Opinions. The earlier list is still shown."
                primary={{ label: "Try refreshing again", onPress: () => void reload() }}
              />
            ) : null}
          </View>
        }
        ListEmptyComponent={
          <EmptyState
            title="No Opinions yet"
            message={position === null ? undefined : "Try another position filter."}
          />
        }
        ListFooterComponent={footer ? <View style={styles.listEdge}>{footer}</View> : null}
        refreshing={data.refreshing}
        onRefresh={() => void reload()}
        progressViewOffset={spacing.md}
        style={[styles.fill, { backgroundColor: colors.background }]}
      />
    </Screen>
  );
}

function Discussion({ accountId, storyId }: { accountId: string; storyId: string }) {
  const router = useRouter();
  const sitemap = useSitemap();
  const [position, setPosition] = useState<PositionValue | null>(null);
  const participation = useStoryParticipation(accountId, storyId);
  // These destinations are deliberately absent until their respective issues
  // ship. The same screen activates both affordances once routes are present.
  const composerReady = hasRoute(sitemap, /^\/stories\/\[[^\]]+\]\/opinions\/compose$/);
  const threadReady = hasRoute(sitemap, /^\/opinions\/\[[^\]]+\]$/);
  const header = (
    <View style={styles.header}>
      <AppText variant="title">Opinions from Pulso users</AppText>
      <AppText tone="muted">
        These are people&apos;s views, not facts about the Story. Newest first.
      </AppText>
      <ParticipationBanner
        value={participation.data}
        onCompose={composerReady ? () => router.push(storyOpinionComposeHref(storyId)) : undefined}
      />
      <PositionFilters value={position} onChange={setPosition} />
    </View>
  );
  return (
    <DiscussionPanel
      key={position ?? "all"}
      accountId={accountId}
      storyId={storyId}
      position={position}
      header={header}
      threadReady={threadReady}
      refreshParticipation={() => void participation.refetch()}
    />
  );
}

export function StoryOpinionsScreen({ storyIdParam }: { storyIdParam: unknown }) {
  const accountId = useAccountId();
  const storyId = parseStoryId(storyIdParam);
  if (storyId === null) return <InvalidStoryLink />;
  if (accountId === null) return null;
  return <Discussion key={`${accountId}:${storyId}`} accountId={accountId} storyId={storyId} />;
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  header: { gap: spacing.sm },
  filters: { flexDirection: "row", flexWrap: "wrap", gap: spacing.sm },
  chip: {
    minHeight: MIN_TOUCH_TARGET,
    paddingHorizontal: spacing.sm,
    borderRadius: radius.md,
    borderWidth: 2,
    justifyContent: "center",
  },
  pressed: { opacity: 0.7 },
  banner: { gap: spacing.xs, padding: spacing.sm, borderWidth: 1, borderRadius: radius.md },
  listEdge: { paddingVertical: spacing.sm, gap: spacing.sm },
  separator: { height: spacing.sm },
});
