import { useRouter } from "expo-router";
import { useState, type ReactNode } from "react";
import { FlatList, Pressable, StyleSheet, View } from "react-native";

import { ApiError } from "@/api/errors";
import { POSITION_VALUES, type Participation, type PositionValue } from "@/api/types";
import { AppText } from "@/components/AppText";
import { Button } from "@/components/Button";
import { POSITIONS } from "@/components/positions";
import { Screen } from "@/components/Screen";
import { EmptyState, ErrorNotice, ErrorState, LoadingState } from "@/components/StatusState";
import { InvalidStoryLink, StoryLoadError } from "@/features/stories/StoryScreens";
import {
  opinionHref,
  parsePositionFilter,
  parseStoryId,
  storyOpinionComposeHref,
} from "@/navigation/routes";
import { useAccountId } from "@/session/SessionProvider";
import { MIN_TOUCH_TARGET, radius, spacing, useTheme } from "@/theme";

import { OpinionCard } from "./OpinionCard";
import { useStoryOpinions, useStoryParticipation } from "./useStoryOpinions";

const EDGES = ["bottom", "left", "right"] as const;
const FILTERS: { label: string; value: PositionValue | null }[] = [
  { label: "All", value: null },
  ...POSITION_VALUES.map((value) => ({ label: POSITIONS[value].name, value })),
];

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
                  focused === filter.label || selected ? colors.brandPrimary : colors.borderStrong,
              },
              selected && { backgroundColor: colors.brandPrimary },
              pressed && styles.pressed,
            ]}
          >
            <AppText
              variant="label"
              style={selected ? { color: colors.brandOnPrimary } : undefined}
            >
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
      <View style={[styles.banner, { borderColor: colors.borderSubtle }]}>
        <AppText variant="label">Your Opinion was removed.</AppText>
        {reason ? <AppText>Reason: {reason.replace(/_/g, " ")}</AppText> : null}
        <AppText tone="secondary">Delete to post again.</AppText>
        {onCompose ? (
          <Button label="Manage Opinion" onPress={onCompose} variant="secondary" />
        ) : null}
      </View>
    );
  }
  if (opinion?.state === "PUBLISHED") {
    return (
      <View style={[styles.banner, { borderColor: colors.borderSubtle }]}>
        <AppText variant="label">Your Opinion · {POSITIONS[opinion.position].does}</AppText>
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
  refreshParticipation,
}: {
  accountId: string;
  storyId: string;
  position: PositionValue | null;
  header: ReactNode;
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
      <ErrorNotice
        message={
          pageStatus === "expired"
            ? "This list has expired. Reload to see the current Opinions."
            : "You reached the limit for this list."
        }
        primary={{ label: "Reload Opinions", onPress: () => void reload() }}
      />
    ) : pageStatus === "error" ? (
      <ErrorNotice
        message="Could not load more Opinions."
        primary={{ label: "Retry more Opinions", onPress: () => data.loadMore(true) }}
      />
    ) : pageStatus === "idle" ? (
      <Button label="Load more Opinions" onPress={() => data.loadMore()} variant="secondary" />
    ) : data.items.length ? (
      <AppText tone="secondary">You’ve reached the end of the Opinions.</AppText>
    ) : null;
  return (
    <Screen edges={[...EDGES]} scroll={false}>
      <FlatList
        testID="story-opinions-list"
        data={data.items}
        keyExtractor={(item) => item.id}
        renderItem={({ item }) => (
          <OpinionCard
            opinion={item}
            replyHref={opinionHref(item.id)}
            controls={{ accountId, refresh: reload }}
          />
        )}
        ItemSeparatorComponent={() => <View style={styles.separator} />}
        ListHeaderComponent={
          <View style={styles.listEdge}>
            {header}
            {refreshError ? (
              <ErrorNotice
                message="Could not refresh Opinions. The earlier list is still shown."
                primary={{ label: "Try refreshing again", onPress: () => void reload() }}
              />
            ) : null}
          </View>
        }
        ListEmptyComponent={
          <EmptyState
            icon="message-circle"
            title="No Opinions yet"
            message={position === null ? undefined : "Try another position filter."}
          />
        }
        ListFooterComponent={footer ? <View style={styles.listEdge}>{footer}</View> : null}
        refreshing={data.refreshing}
        onRefresh={() => void reload()}
        progressViewOffset={spacing[16]}
        style={[styles.fill, { backgroundColor: colors.bgCanvas }]}
      />
    </Screen>
  );
}

function Discussion({
  accountId,
  storyId,
  initialPosition,
}: {
  accountId: string;
  storyId: string;
  initialPosition: PositionValue | null;
}) {
  const router = useRouter();
  const [position, setPosition] = useState<PositionValue | null>(initialPosition);
  const participation = useStoryParticipation(accountId, storyId);
  const header = (
    <View style={styles.header}>
      <AppText variant="screenTitle">Opinions from Pulso users</AppText>
      <AppText tone="secondary">
        These are people&apos;s views, not facts about the Story. Newest first.
      </AppText>
      <ParticipationBanner
        value={participation.data}
        onCompose={() => router.push(storyOpinionComposeHref(storyId))}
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
      refreshParticipation={() => void participation.refetch()}
    />
  );
}

export function StoryOpinionsScreen({
  storyIdParam,
  positionParam,
}: {
  storyIdParam: unknown;
  /** Opens the list on one position filter, e.g. from the Pulse; anything else means All. */
  positionParam?: unknown;
}) {
  const accountId = useAccountId();
  const storyId = parseStoryId(storyIdParam);
  if (storyId === null) return <InvalidStoryLink />;
  if (accountId === null) return null;
  return (
    <Discussion
      key={`${accountId}:${storyId}`}
      accountId={accountId}
      storyId={storyId}
      initialPosition={parsePositionFilter(positionParam)}
    />
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  header: { gap: spacing[8] },
  filters: { flexDirection: "row", flexWrap: "wrap", gap: spacing[8] },
  chip: {
    minHeight: MIN_TOUCH_TARGET,
    paddingHorizontal: spacing[8],
    borderRadius: radius.md,
    borderWidth: 2,
    justifyContent: "center",
  },
  pressed: { opacity: 0.7 },
  banner: { gap: spacing[4], padding: spacing[8], borderWidth: 1, borderRadius: radius.md },
  listEdge: { paddingVertical: spacing[8], gap: spacing[8] },
  separator: { height: spacing[8] },
});
