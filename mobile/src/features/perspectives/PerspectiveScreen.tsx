import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "expo-router";
import type { ReactNode } from "react";
import { FlatList, Pressable, StyleSheet, View } from "react-native";

import type { PerspectiveDetail, PerspectiveRef, PositionValue } from "@/api/types";
import { AppText } from "@/components/AppText";
import { Button } from "@/components/Button";
import { Screen } from "@/components/Screen";
import { ErrorState, LoadingState } from "@/components/StatusState";
import { OpinionCard } from "@/features/opinions/OpinionCard";
import { StoryLoadError } from "@/features/stories/StoryScreens";
import {
  FEED_HREF,
  opinionHref,
  parsePerspectiveId,
  perspectiveHref,
  storyPulseHref,
} from "@/navigation/routes";
import { useAccountId } from "@/session/SessionProvider";
import { radius, spacing, useTheme } from "@/theme";

import { classifyEngineReadFailure } from "./engineCache";
import {
  OWN_MEMBERSHIP,
  PULSE_POSITION_LABELS,
  SYSTEM_LABEL,
  UPDATING_PERSPECTIVES,
} from "./PulseScreen";
import { knownStoryId, usePerspective } from "./usePerspective";

const EDGES = ["bottom", "left", "right"] as const;

export const PERSPECTIVE_CHANGED = "This Perspective changed as new Opinions arrived.";

/**
 * Who holds the other position, as the counterpoint card names it (ADR-0018):
 * the card names that position only, never a rebuttal or a verdict.
 * UNDECIDED neither gives nor receives counterpoints; its entry only keeps the
 * copy total over the decoded values.
 */
export const COUNTERPOINT_PEOPLE: Record<PositionValue, string> = {
  SUPPORT: "support",
  OPPOSE: "oppose",
  PARTIAL: "partly agree",
  UNDECIDED: "are still forming a view",
};

export function counterpointLine(position: PositionValue): string {
  return `A view on the same point from people who ${COUNTERPOINT_PEOPLE[position]}`;
}

function opinionCount(count: number): string {
  return `${count} ${count === 1 ? "Opinion" : "Opinions"}`;
}

function termsText(terms: readonly string[]): string {
  return terms.length ? terms.join(" · ") : "Perspective";
}

function termsLabel(terms: readonly string[]): string {
  return terms.length ? `${terms.join(", ")}, system label` : "Perspective";
}

function SystemTerms({ terms, title = false }: { terms: readonly string[]; title?: boolean }) {
  return (
    <View
      accessible
      accessibilityLabel={`${termsLabel(terms)}, not written by a person`}
      style={styles.terms}
    >
      <AppText variant={title ? "title" : "label"}>{termsText(terms)}</AppText>
      <AppText tone="muted" variant="caption">
        {SYSTEM_LABEL}
      </AppText>
    </View>
  );
}

/** A link to a related Perspective; it announces the position it opens. */
function RelatedPerspective({
  item,
  label,
  description,
  testID,
}: {
  item: PerspectiveRef;
  label: string;
  description: string;
  testID: string;
}) {
  const { colors } = useTheme();
  const router = useRouter();
  const people = `people who ${COUNTERPOINT_PEOPLE[item.position]}`;
  return (
    <Pressable
      accessibilityRole="link"
      accessibilityLabel={`${label}: ${people}. ${termsLabel(item.label_terms)}. ${opinionCount(item.member_count)}`}
      accessibilityHint={`Opens the Perspective of ${people}`}
      onPress={() => router.push(perspectiveHref(item.id))}
      style={({ pressed }) => [
        styles.card,
        { backgroundColor: colors.surface, borderColor: colors.border },
        pressed && styles.pressed,
      ]}
      testID={testID}
    >
      <AppText>{description}</AppText>
      <AppText variant="label">{termsText(item.label_terms)}</AppText>
      <AppText tone="muted" variant="caption">
        {SYSTEM_LABEL}
      </AppText>
      <AppText>{opinionCount(item.member_count)}</AppText>
    </Pressable>
  );
}

function Header({
  accountId,
  perspective,
  refreshFailed,
  refresh,
  members,
}: {
  accountId: string;
  perspective: PerspectiveDetail;
  refreshFailed: boolean;
  refresh: () => Promise<unknown>;
  members: ReactNode;
}) {
  const { colors } = useTheme();
  return (
    <View style={styles.header}>
      <SystemTerms terms={perspective.label_terms} title />
      <AppText>Position: {PULSE_POSITION_LABELS[perspective.position]}</AppText>
      <AppText testID="perspective-grouped">
        Grouped by Pulso from {opinionCount(perspective.member_count)}
      </AppText>
      {perspective.state === "UPDATING" ? (
        <View
          accessibilityLiveRegion="polite"
          style={[styles.banner, { borderColor: colors.border }]}
        >
          <AppText>{UPDATING_PERSPECTIVES}</AppText>
        </View>
      ) : null}
      {perspective.viewer.is_member ? <AppText variant="label">{OWN_MEMBERSHIP}</AppText> : null}
      {refreshFailed ? (
        <ErrorState
          message="Could not refresh this Perspective. The earlier details are still shown."
          primary={{ label: "Try refreshing again", onPress: () => void refresh() }}
        />
      ) : null}

      {perspective.representatives.length ? (
        <View style={styles.section} testID="perspective-representatives">
          <AppText variant="heading">Representative Opinions</AppText>
          {perspective.representatives.map((opinion) => (
            <OpinionCard
              key={opinion.id}
              opinion={opinion}
              replyHref={opinionHref(opinion.id)}
              controls={{ accountId, refresh }}
            />
          ))}
        </View>
      ) : null}

      {perspective.counterpoint ? (
        <View style={styles.section}>
          <AppText variant="heading">Counterpoint</AppText>
          <RelatedPerspective
            item={perspective.counterpoint}
            label="Counterpoint"
            description={counterpointLine(perspective.counterpoint.position)}
            testID="perspective-counterpoint"
          />
        </View>
      ) : null}

      {perspective.counterpoint_of.length ? (
        <View style={styles.section} testID="perspective-counterpoint-of">
          <AppText variant="heading">Counterpoint of</AppText>
          {perspective.counterpoint_of.map((item) => (
            <RelatedPerspective
              key={item.id}
              item={item}
              label="Counterpoint of"
              description={`From people who ${COUNTERPOINT_PEOPLE[item.position]}`}
              testID={`perspective-counterpoint-of-${item.id}`}
            />
          ))}
        </View>
      ) : null}

      <AppText variant="heading">All Opinions in this Perspective</AppText>
      {members}
    </View>
  );
}

/** A retired, absent or too-small Perspective: no obsolete details are shown. */
function PerspectiveChanged({ storyId }: { storyId: string | null }) {
  const router = useRouter();
  const feed = { label: "Go to Feed", onPress: () => router.replace(FEED_HREF) };
  return (
    <Screen edges={[...EDGES]}>
      <ErrorState
        title="Perspective changed"
        message={PERSPECTIVE_CHANGED}
        primary={
          storyId
            ? {
                label: "Back to the Pulse",
                onPress: () => router.dismissTo(storyPulseHref(storyId)),
              }
            : feed
        }
        secondary={storyId ? feed : undefined}
      />
    </Screen>
  );
}

function PerspectiveNotFound({ message }: { message: string }) {
  const router = useRouter();
  return (
    <Screen edges={[...EDGES]}>
      <ErrorState
        title="Perspective not found"
        message={message}
        primary={{
          label: "Go back",
          onPress: () => (router.canGoBack() ? router.back() : router.replace(FEED_HREF)),
        }}
        secondary={{ label: "Go to Feed", onPress: () => router.replace(FEED_HREF) }}
      />
    </Screen>
  );
}

function PerspectiveContent({
  accountId,
  perspectiveId,
}: {
  accountId: string;
  perspectiveId: string;
}) {
  const { colors } = useTheme();
  const client = useQueryClient();
  const { detail, members, items, pageStatus, loadMore, refreshing, refresh } = usePerspective(
    accountId,
    perspectiveId,
  );
  const failure = detail.error ? classifyEngineReadFailure(detail.error) : null;
  const firstPageFailure =
    members.data === undefined && members.isError ? classifyEngineReadFailure(members.error) : null;

  if (failure === "perspective_changed" || firstPageFailure === "perspective_changed")
    return <PerspectiveChanged storyId={knownStoryId(client, accountId, perspectiveId)} />;
  if (failure === "perspective_not_found")
    return <PerspectiveNotFound message="This Perspective does not exist." />;
  if (failure === "story_unavailable" || failure === "story_not_found")
    return (
      <Screen edges={[...EDGES]}>
        <StoryLoadError error={detail.error} onRetry={() => void refresh()} />
      </Screen>
    );
  if (detail.data === undefined)
    return (
      <Screen edges={[...EDGES]}>
        {detail.isError ? (
          <ErrorState
            title="This Perspective is unavailable right now"
            message="Could not load this Perspective. Check your connection and try again."
            primary={{ label: "Try again", onPress: () => void refresh() }}
          />
        ) : (
          <LoadingState label="Loading this Perspective" />
        )}
      </Screen>
    );

  const membersState =
    members.data === undefined ? (
      members.isError ? (
        <ErrorState
          message="Could not load the Opinions in this Perspective."
          primary={{ label: "Retry Opinions", onPress: () => void members.refetch() }}
        />
      ) : (
        <LoadingState label="Loading Opinions" />
      )
    ) : null;

  const footer =
    members.data === undefined ? null : pageStatus === "loading" ? (
      <LoadingState label="Loading more Opinions" />
    ) : pageStatus === "expired" || pageStatus === "bound" ? (
      <ErrorState
        message={
          pageStatus === "expired"
            ? "This list has expired. Reload to see the current Opinions."
            : "You reached the limit for this list."
        }
        primary={{ label: "Reload Opinions", onPress: () => void refresh() }}
      />
    ) : pageStatus === "error" ? (
      <ErrorState
        message="Could not load more Opinions."
        primary={{ label: "Retry more Opinions", onPress: () => loadMore(true) }}
      />
    ) : pageStatus === "idle" ? (
      <Button label="Load more Opinions" onPress={() => loadMore()} variant="secondary" />
    ) : items.length ? (
      <AppText tone="muted">You’ve reached the end of this Perspective’s Opinions.</AppText>
    ) : null;

  return (
    <Screen edges={[...EDGES]} scroll={false}>
      <FlatList
        testID={`perspective-${perspectiveId}-list`}
        data={items}
        keyExtractor={(item) => item.id}
        renderItem={({ item }) => (
          <OpinionCard
            opinion={item}
            replyHref={opinionHref(item.id)}
            controls={{ accountId, refresh }}
          />
        )}
        ItemSeparatorComponent={() => <View style={styles.separator} />}
        ListHeaderComponent={
          <View style={styles.listEdge}>
            <Header
              accountId={accountId}
              perspective={detail.data}
              refreshFailed={detail.isRefetchError}
              refresh={refresh}
              members={membersState}
            />
          </View>
        }
        ListFooterComponent={footer ? <View style={styles.listEdge}>{footer}</View> : null}
        refreshing={refreshing}
        onRefresh={() => void refresh()}
        progressViewOffset={spacing.md}
        contentContainerStyle={styles.content}
        style={[styles.fill, { backgroundColor: colors.background }]}
      />
    </Screen>
  );
}

/**
 * One Perspective (#99): the system label, its size, up to three representative
 * Opinions, every member Opinion and its counterpoint links in both directions.
 */
export function PerspectiveScreen({ perspectiveIdParam }: { perspectiveIdParam: unknown }) {
  const accountId = useAccountId();
  const perspectiveId = parsePerspectiveId(perspectiveIdParam);
  const router = useRouter();
  if (perspectiveId === null)
    return (
      <Screen edges={[...EDGES]}>
        <ErrorState
          title="Perspective not found"
          message="This Perspective link is not valid."
          primary={{ label: "Go to Feed", onPress: () => router.replace(FEED_HREF) }}
        />
      </Screen>
    );
  if (accountId === null) return null;
  return (
    <PerspectiveContent
      key={`${accountId}:${perspectiveId}`}
      accountId={accountId}
      perspectiveId={perspectiveId}
    />
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  content: { flexGrow: 1, paddingHorizontal: spacing.md },
  header: { gap: spacing.md },
  section: { gap: spacing.sm },
  terms: { gap: spacing.xs },
  card: { padding: spacing.md, borderWidth: 1, borderRadius: radius.md, gap: spacing.xs },
  pressed: { opacity: 0.7 },
  banner: { padding: spacing.sm, borderWidth: 1, borderRadius: radius.md },
  listEdge: { paddingVertical: spacing.sm, gap: spacing.sm },
  separator: { height: spacing.sm },
});
