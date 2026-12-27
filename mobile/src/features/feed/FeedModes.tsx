import { useQueryClient } from "@tanstack/react-query";
import { useFocusEffect, useIsFocused, useRouter } from "expo-router";
import { useCallback, useRef, useState, type ReactNode } from "react";
import { Pressable, StyleSheet, View } from "react-native";

import { AppText } from "@/components/AppText";
import { Button } from "@/components/Button";
import { LoadingState } from "@/components/StatusState";
import { PAUSED_TEXT, UPDATE_APP_TEXT } from "@/features/recommendation/copy";
import {
  chooseFeedMode,
  useForYouState,
  type FeedMode,
} from "@/features/recommendation/forYouState";
import { WriteFailure } from "@/features/recommendation/PreferencesGate";
import {
  noticeStatus,
  usePreferences,
  usePreferenceWrite,
} from "@/features/recommendation/usePreferences";
import { PERSONALIZATION_NOTICE_HREF } from "@/navigation/routes";
import { MIN_TOUCH_TARGET, radius, spacing, useTheme } from "@/theme";

import { ForYouError } from "./ForYouError";

const MODES: { mode: FeedMode; label: string }[] = [
  { mode: "for_you", label: "For you" },
  { mode: "latest", label: "Latest" },
];

function ModeControl({ mode, onChange }: { mode: FeedMode; onChange: (mode: FeedMode) => void }) {
  const { colors } = useTheme();
  const [focused, setFocused] = useState<FeedMode | null>(null);
  return (
    <View accessibilityLabel="Feed order" accessibilityRole="tablist" style={styles.control}>
      {MODES.map((option) => {
        const selected = option.mode === mode;
        const highlighted = selected || focused === option.mode;
        return (
          <Pressable
            key={option.mode}
            accessibilityRole="tab"
            accessibilityState={{ selected }}
            onBlur={() => setFocused(null)}
            onFocus={() => setFocused(option.mode)}
            onPress={() => onChange(option.mode)}
            style={({ pressed }) => [
              styles.option,
              { borderColor: highlighted ? colors.brandPrimary : colors.borderStrong },
              selected && { backgroundColor: colors.brandPrimary },
              pressed && styles.pressed,
            ]}
          >
            <AppText
              style={selected ? { color: colors.brandOnPrimary } : undefined}
              variant="label"
            >
              {option.label}
            </AppText>
          </Pressable>
        );
      })}
    </View>
  );
}

function PausedBanner({ accountId, onResumed }: { accountId: string; onResumed: () => void }) {
  const { update, pending, failed } = usePreferenceWrite(accountId);
  return (
    <View style={styles.banner} testID="feed-paused">
      <AppText accessibilityLiveRegion="polite">{PAUSED_TEXT}</AppText>
      <WriteFailure failed={failed} />
      <Button
        busy={pending}
        hint="Turns personalization on again and opens For you"
        label="Resume"
        onPress={() =>
          void update({ state: "ACTIVE" }).then((confirmed) => confirmed && onResumed())
        }
        variant="secondary"
      />
    </View>
  );
}

/** Keeps a list mounted, with its scroll position, while the other mode is shown. */
function Layer({ shown, children }: { shown: boolean; children: ReactNode }) {
  return (
    <View
      accessibilityElementsHidden={!shown}
      importantForAccessibility={shown ? "auto" : "no-hide-descendants"}
      style={shown ? styles.fill : styles.covered}
    >
      {children}
    </View>
  );
}

/**
 * For you and Latest, one tap apart. A mode is requested only once the reader
 * is on it. The reader's preferences decide first: a notice they have not seen
 * opens before For you, and a paused account sees Latest and how to resume.
 */
export function FeedModes({
  accountId,
  renderList,
}: {
  accountId: string;
  renderList: (list: { mode: FeedMode; shown: boolean; onShowLatest: () => void }) => ReactNode;
}) {
  const client = useQueryClient();
  const router = useRouter();
  const focused = useIsFocused();
  const state = useForYouState(accountId);
  const query = usePreferences(accountId);
  const choose = useCallback(
    (mode: FeedMode) => chooseFeedMode(client, accountId, mode),
    [client, accountId],
  );
  const showLatest = useCallback(() => choose("latest"), [choose]);

  const preferences = query.data;
  const paused = preferences?.state === "PAUSED";
  const notice = preferences && !paused ? noticeStatus(preferences) : null;
  const mode = paused ? "latest" : state.mode;

  // Leaving the notice without an answer means "Not now", so it never opens in a loop.
  const asked = useRef(false);
  const needsNotice = mode === "for_you" && notice === "required";
  useFocusEffect(
    useCallback(() => {
      if (!needsNotice) {
        asked.current = false;
      } else if (asked.current) {
        asked.current = false;
        showLatest();
      } else {
        asked.current = true;
        router.push(PERSONALIZATION_NOTICE_HREF);
      }
    }, [needsNotice, router, showLatest]),
  );

  // A list mounts when the reader first gets to it; For you again for each new selection.
  const [latestOpened, setLatestOpened] = useState(false);
  const [openedSelection, setOpenedSelection] = useState<number | null>(null);
  if (mode === "latest" && !latestOpened) setLatestOpened(true);
  if (mode === "for_you" && notice === "seen" && focused && openedSelection !== state.selection)
    setOpenedSelection(state.selection);
  const forYouOpened = notice === "seen" && openedSelection === state.selection;

  return (
    <View style={styles.modes}>
      {paused ? (
        <PausedBanner accountId={accountId} onResumed={() => choose("for_you")} />
      ) : (
        <ModeControl mode={mode} onChange={choose} />
      )}
      {forYouOpened ? (
        <Layer key={`for-you-${state.selection}`} shown={mode === "for_you"}>
          {renderList({ mode: "for_you", shown: mode === "for_you", onShowLatest: showLatest })}
        </Layer>
      ) : mode === "latest" ? null : notice === "app_outdated" ? (
        <View style={styles.banner}>
          <AppText>{UPDATE_APP_TEXT}</AppText>
          <Button label="Show Latest" onPress={showLatest} stretch />
        </View>
      ) : query.isError && !query.isFetching && !preferences ? (
        <ForYouError onRetry={() => void query.refetch()} onShowLatest={showLatest} />
      ) : (
        <LoadingState label="Loading For you" />
      )}
      {latestOpened ? (
        <Layer key="latest" shown={mode === "latest"}>
          {renderList({ mode: "latest", shown: mode === "latest", onShowLatest: showLatest })}
        </Layer>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  modes: { flex: 1, gap: spacing[16] },
  fill: { flex: 1 },
  covered: { display: "none" },
  control: { flexDirection: "row", flexWrap: "wrap", gap: spacing[8] },
  option: {
    minHeight: MIN_TOUCH_TARGET,
    paddingHorizontal: spacing[16],
    borderRadius: radius.md,
    borderWidth: 2,
    justifyContent: "center",
  },
  pressed: { opacity: 0.7 },
  banner: { gap: spacing[8] },
});
