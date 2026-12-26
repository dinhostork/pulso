import { useRouter } from "expo-router";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef } from "react";
import {
  ActivityIndicator,
  FlatList,
  RefreshControl,
  StyleSheet,
  View,
  type CellRendererProps,
  type LayoutChangeEvent,
  type NativeScrollEvent,
  type NativeSyntheticEvent,
} from "react-native";

import { AppText } from "@/components/AppText";
import { Button } from "@/components/Button";
import { Screen } from "@/components/Screen";
import { EmptyState, ErrorState, LoadingState } from "@/components/StatusState";
import { FOR_YOU_ENABLED } from "@/config/features";
import { useFeedExposure } from "@/features/impressions/FeedImpressions";
import {
  END_OF_SELECTION_TEXT,
  NO_SIGNALS_TEXT,
  SELECTION_EXPIRED_TEXT,
} from "@/features/recommendation/copy";
import { useForYouState, type FeedMode } from "@/features/recommendation/forYouState";
import {
  PERSONALIZATION_HREF,
  personalizationAreasHref,
  storyHref,
  storySourcesHref,
} from "@/navigation/routes";
import { AccountActions } from "@/session/components/AccountActions";
import { useAccountId } from "@/session/SessionProvider";
import { spacing, useTheme } from "@/theme";

import { FeedModes } from "./FeedModes";
import type { FeedItem } from "./feedPages";
import { ForYouCard } from "./ForYouCard";
import { ForYouError } from "./ForYouError";
import { StoryCard } from "./StoryCard";
import { useFeed, type FeedController } from "./useFeed";
import { FeedVisibilityTracker, type CardVisibility } from "./visibility";

const VisibilityContext = createContext<FeedVisibilityTracker | null>(null);

interface Row extends FeedItem {
  /** The place of a "Not interested" card: it keeps its position but shows no Story. */
  hidden: boolean;
}

/** Reports each laid-out card's geometry to the visibility seam; nothing else. */
function FeedCell({ item, onLayout, children, ...props }: CellRendererProps<Row>) {
  const tracker = useContext(VisibilityContext);
  const { story, position, hidden } = item;
  useEffect(() => {
    if (tracker === null) return;
    if (hidden) tracker.removeCard(story.id);
    return () => tracker.removeCard(story.id);
  }, [tracker, story.id, hidden]);
  useEffect(() => tracker?.setPosition(story.id, position), [tracker, story.id, position]);
  return (
    <View
      {...props}
      onLayout={(event: LayoutChangeEvent) => {
        onLayout?.(event);
        const { y, height } = event.nativeEvent.layout;
        if (!hidden) tracker?.setCard(story.id, position, { top: y, height });
      }}
      testID={`feed-cell-${story.id}`}
    >
      {children}
    </View>
  );
}

function RefreshNotice({ feed, mode }: { feed: FeedController; mode: FeedMode }) {
  if (feed.refreshStatus !== "failed") return null;
  return (
    <View style={styles.notice} testID="feed-refresh-error">
      <AppText accessibilityLiveRegion="polite" accessibilityRole="alert">
        {mode === "for_you" ? "For you" : "The Feed"} could not be refreshed. The Stories below were
        loaded earlier.
      </AppText>
      <Button
        label="Try refreshing again"
        onPress={() => void feed.refresh()}
        variant="secondary"
      />
    </View>
  );
}

function Footer({ feed, onRestart }: { feed: FeedController; onRestart: () => void }) {
  const { colors } = useTheme();
  switch (feed.nextPageStatus) {
    case "loading":
      return (
        <View accessibilityLiveRegion="polite" style={styles.footer} testID="feed-footer-loading">
          <ActivityIndicator accessibilityLabel="Loading more Stories" color={colors.accent} />
        </View>
      );
    case "error":
      return (
        <View style={styles.footer} testID="feed-footer-error">
          <AppText accessibilityRole="alert">More Stories could not be loaded.</AppText>
          <Button label="Try again" onPress={feed.retryNextPage} variant="secondary" />
        </View>
      );
    case "expired":
      return (
        <View style={styles.footer} testID="feed-footer-expired">
          <AppText accessibilityRole="alert">
            This Feed has expired. Restart to continue with the newest Stories.
          </AppText>
          <Button
            busy={feed.refreshStatus === "refreshing"}
            label="Restart from the newest Stories"
            onPress={onRestart}
            variant="secondary"
          />
        </View>
      );
    case "bound":
      return (
        <View style={styles.footer} testID="feed-footer-bound">
          <AppText tone="muted">
            You have reached the most Stories the Feed keeps loaded at once.
          </AppText>
          <Button
            busy={feed.refreshStatus === "refreshing"}
            label="Restart from the newest Stories"
            onPress={onRestart}
            variant="secondary"
          />
        </View>
      );
    case "end":
      return (
        <View style={styles.footer} testID="feed-footer-end">
          <AppText tone="muted">You have reached the end of the Feed.</AppText>
        </View>
      );
    default:
      return null;
  }
}

/** The order was fixed when it was loaded, so its end always offers a new one. */
function ForYouFooter({
  feed,
  onRestart,
  onShowLatest,
}: {
  feed: FeedController;
  onRestart: () => void;
  onShowLatest: () => void;
}) {
  const { nextPageStatus } = feed;
  if (nextPageStatus === "idle" || nextPageStatus === "loading" || nextPageStatus === "error")
    return <Footer feed={feed} onRestart={onRestart} />;
  const expired = nextPageStatus === "expired";
  return (
    <View style={styles.footer} testID={`for-you-footer-${expired ? "expired" : "end"}`}>
      <AppText
        accessibilityRole={expired ? "alert" : undefined}
        tone={expired ? undefined : "muted"}
      >
        {expired ? SELECTION_EXPIRED_TEXT : END_OF_SELECTION_TEXT}
      </AppText>
      <Button
        busy={feed.refreshStatus === "refreshing"}
        label="Refresh"
        onPress={onRestart}
        variant="secondary"
      />
      <Button label="Show Latest" onPress={onShowLatest} variant="secondary" />
    </View>
  );
}

function NoSignalsInvitation() {
  const router = useRouter();
  return (
    <View style={styles.notice} testID="for-you-no-signals">
      <AppText>{NO_SIGNALS_TEXT}</AppText>
      <Button
        label="Choose areas"
        onPress={() => router.push(personalizationAreasHref())}
        variant="secondary"
      />
    </View>
  );
}

function FeedHeaderActions() {
  const router = useRouter();
  return (
    <>
      {FOR_YOU_ENABLED ? (
        <Button
          label="Personalization"
          onPress={() => router.push(PERSONALIZATION_HREF)}
          variant="secondary"
        />
      ) : null}
      <AccountActions />
    </>
  );
}

/**
 * The paginated Story Feed. It renders the server's order for the signed-in
 * account, newest first in Latest or chosen for the reader in For you, and keeps
 * its scroll position while Story and source screens are pushed above it.
 */
export function FeedScreen({
  onVisibilityChange,
}: {
  /** An extra, stable observer of the visibility reports that also feed exposure qualification. */
  onVisibilityChange?: (cards: CardVisibility[]) => void;
}) {
  const accountId = useAccountId();
  return (
    <Screen headerAction={<FeedHeaderActions />} scroll={false} title="Feed">
      {accountId === null ? null : FOR_YOU_ENABLED ? (
        <FeedModes
          key={accountId}
          accountId={accountId}
          renderList={(list) => (
            <FeedContent accountId={accountId} onVisibilityChange={onVisibilityChange} {...list} />
          )}
        />
      ) : (
        <FeedContent
          key={accountId}
          accountId={accountId}
          onVisibilityChange={onVisibilityChange}
        />
      )}
    </Screen>
  );
}

const NOT_USED = () => {};

/** One mode's list. `shown` is false while the other mode covers it, still mounted. */
function FeedContent({
  accountId,
  mode = "latest",
  shown = true,
  onShowLatest = NOT_USED,
  onVisibilityChange,
}: {
  accountId: string;
  mode?: FeedMode;
  shown?: boolean;
  onShowLatest?: () => void;
  onVisibilityChange?: (cards: CardVisibility[]) => void;
}) {
  const router = useRouter();
  const feed = useFeed(accountId, mode);
  const { dismissals } = useForYouState(accountId);
  const { colors } = useTheme();
  const list = useRef<FlatList<Row>>(null);
  const forYou = mode === "for_you";
  const rows = useMemo(
    () =>
      feed.items.map((item): Row => {
        const phase = forYou ? dismissals[item.story.id] : undefined;
        return { ...item, hidden: phase !== undefined && phase !== "not_dismissed" };
      }),
    [feed.items, forYou, dismissals],
  );

  // Geometry feeds exposure qualification (#51); rendering never waits on it.
  const observeExposure = useFeedExposure({
    surface: forYou ? "FOR_YOU_FEED" : "HOME_FEED",
    shown,
    refreshGeneration: feed.refreshGeneration,
  });
  const tracker = useMemo(
    () =>
      new FeedVisibilityTracker((cards) => {
        observeExposure(cards);
        onVisibilityChange?.(cards);
      }),
    [observeExposure, onVisibilityChange],
  );
  const viewportHeight = useRef(0);
  const viewportOffset = useRef(0);

  const openStory = useCallback((storyId: string) => router.push(storyHref(storyId)), [router]);
  const openSources = useCallback(
    (storyId: string) => router.push(storySourcesHref(storyId)),
    [router],
  );
  const restart = useCallback(() => {
    void feed.refresh().then((replaced) => {
      if (replaced) list.current?.scrollToOffset({ offset: 0, animated: false });
    });
  }, [feed]);

  if (feed.status === "loading")
    return <LoadingState label={forYou ? "Loading For you" : "Loading Stories"} />;
  if (feed.status === "error") {
    return forYou ? (
      <ForYouError onRetry={feed.retryFirstLoad} onShowLatest={onShowLatest} />
    ) : (
      <ErrorState
        message="The Feed could not be loaded. Check your connection and try again."
        primary={{ label: "Try again", onPress: feed.retryFirstLoad }}
        title="Feed unavailable"
      />
    );
  }
  if (feed.items.length === 0 && feed.nextPageStatus === "end") {
    return (
      <View style={styles.fill}>
        <RefreshNotice feed={feed} mode={mode} />
        <EmptyState
          action={{
            label: feed.refreshStatus === "refreshing" ? "Refreshing…" : "Refresh",
            onPress: () => void feed.refresh(),
          }}
          message="Stories appear here once they are ready. There are none right now."
          title="No Stories yet"
        />
      </View>
    );
  }

  return (
    <VisibilityContext.Provider value={tracker}>
      <FlatList
        CellRendererComponent={FeedCell}
        ItemSeparatorComponent={Separator}
        ListFooterComponent={
          forYou ? (
            <ForYouFooter feed={feed} onRestart={restart} onShowLatest={onShowLatest} />
          ) : (
            <Footer feed={feed} onRestart={restart} />
          )
        }
        ListHeaderComponent={
          <>
            <RefreshNotice feed={feed} mode={mode} />
            {forYou && !feed.personalized ? <NoSignalsInvitation /> : null}
          </>
        }
        data={rows}
        keyExtractor={(item) => item.story.id}
        onEndReached={shown ? feed.loadMore : undefined}
        onEndReachedThreshold={0.5}
        onLayout={(event) => {
          viewportHeight.current = event.nativeEvent.layout.height;
          tracker?.setViewport({ offset: viewportOffset.current, height: viewportHeight.current });
        }}
        onScroll={(event: NativeSyntheticEvent<NativeScrollEvent>) => {
          viewportOffset.current = event.nativeEvent.contentOffset.y;
          tracker?.setViewport({
            offset: viewportOffset.current,
            height: event.nativeEvent.layoutMeasurement.height || viewportHeight.current,
          });
        }}
        ref={list}
        refreshControl={
          <RefreshControl
            accessibilityLabel={forYou ? "Refresh For you" : "Refresh the Feed"}
            colors={[colors.accent]}
            onRefresh={() => void feed.refresh()}
            refreshing={feed.refreshStatus === "refreshing"}
            tintColor={colors.accent}
          />
        }
        renderItem={({ item }) =>
          forYou ? (
            <ForYouCard
              accountId={accountId}
              onOpen={openStory}
              onOpenSources={openSources}
              phase={dismissals[item.story.id]}
              recommendation={item.recommendation}
              story={item.story}
            />
          ) : (
            <StoryCard
              accountId={accountId}
              onOpen={openStory}
              onOpenSources={openSources}
              story={item.story}
            />
          )
        }
        scrollEventThrottle={100}
        style={styles.fill}
        testID={forYou ? "for-you-list" : "feed-list"}
      />
    </VisibilityContext.Provider>
  );
}

function Separator() {
  return <View style={styles.separator} />;
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  separator: { height: spacing.md },
  notice: { gap: spacing.sm, paddingBottom: spacing.md },
  footer: { alignItems: "center", gap: spacing.sm, paddingVertical: spacing.lg },
});
