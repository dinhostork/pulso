import { useIsFocused } from "expo-router";
import { createContext, useCallback, useContext, useEffect, useRef, type ReactNode } from "react";
import { StyleSheet, View } from "react-native";

import { FOR_YOU_ENABLED } from "@/config/features";
import { usePreferences } from "@/features/recommendation/usePreferences";

import { useReadingCollection } from "./ReadingProvider";
import type { ReadingScreen, ReadingView } from "./tracker";

/**
 * Only an active account that saw the current notice may be recorded, and only
 * while the app's copy of that answer is current. Unknown means no.
 */
function useCollectionAllowed(accountId: string): boolean {
  const { data, isStale } = usePreferences(accountId, FOR_YOU_ENABLED);
  return FOR_YOU_ENABLED && !isStale && data?.state === "ACTIVE" && data.notice_seen;
}

const SourceContext = createContext<(articleId: string) => () => void>(() => () => {});

/** Reports a publication opened from the surrounding Story; see `ReadingView.source`. */
export function useSourceReport() {
  return useContext(SourceContext);
}

/**
 * Wraps a Story or sources screen and reports it while `ready` (its content is
 * shown). Every touch counts as an interaction; the wrapper never takes one.
 */
export function ReadingArea({
  accountId,
  storyId,
  screen,
  ready,
  children,
}: {
  accountId: string;
  storyId: string;
  screen: ReadingScreen;
  ready: boolean;
  children: ReactNode;
}) {
  const { tracker } = useReadingCollection();
  const allowed = useCollectionAllowed(accountId);
  const focused = useIsFocused();
  const view = useRef<ReadingView | null>(null);

  useEffect(() => {
    const current = tracker.view(storyId, screen);
    view.current = current;
    return () => {
      view.current = null;
      current.release();
    };
  }, [tracker, storyId, screen]);
  const shown = allowed && ready && focused;
  useEffect(() => view.current?.setShown(shown), [tracker, storyId, screen, shown]);

  const source = useCallback(
    (articleId: string) => view.current?.source(articleId) ?? (() => {}),
    [],
  );
  const onTouch = useCallback(() => {
    view.current?.interact();
    return false;
  }, []);
  return (
    <SourceContext.Provider value={source}>
      <View
        onStartShouldSetResponderCapture={onTouch}
        style={styles.fill}
        testID={`reading-${screen}-${storyId}`}
      >
        {children}
      </View>
    </SourceContext.Provider>
  );
}

const styles = StyleSheet.create({ fill: { flex: 1 } });
