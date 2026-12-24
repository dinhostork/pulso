import { useIsFocused } from "expo-router";
import {
  createContext,
  useContext,
  useEffect,
  useState,
  useSyncExternalStore,
  type ReactNode,
} from "react";
import { AppState } from "react-native";

import type { FeedSurface } from "@/api/types";
import type { CardVisibility } from "@/features/feed/visibility";

import { FeedExposureController } from "./exposure";
import type { ImpressionQueue } from "./queue";

const ImpressionQueueContext = createContext<ImpressionQueue | null>(null);

export function ImpressionQueueProvider({
  queue,
  children,
}: {
  queue: ImpressionQueue;
  children: ReactNode;
}) {
  return (
    <ImpressionQueueContext.Provider value={queue}>{children}</ImpressionQueueContext.Provider>
  );
}

function useImpressionQueue(): ImpressionQueue {
  const queue = useContext(ImpressionQueueContext);
  if (queue === null)
    throw new Error("useImpressionQueue must be used inside ImpressionQueueProvider");
  return queue;
}

/** Foreground only while the OS reports the app as active; background and inactive close the gate. */
function useAppActive(): boolean {
  return useSyncExternalStore(
    (onChange) => {
      const subscription = AppState.addEventListener("change", onChange);
      return () => subscription.remove();
    },
    () => AppState.currentState === "active",
  );
}

/**
 * Wires the exposure lifecycle of one Feed surface: a feed session per list
 * mount and per successful explicit refresh (`refreshGeneration`), the gate
 * (this list is `shown`, its route focused and the app in the foreground), and
 * a best-effort flush when the gate closes. Returns the stable visibility
 * observer for the list; the Feed never waits on delivery.
 */
export function useFeedExposure({
  surface,
  shown,
  refreshGeneration,
}: {
  surface: FeedSurface;
  shown: boolean;
  refreshGeneration: number;
}): (cards: CardVisibility[]) => void {
  const queue = useImpressionQueue();
  const focused = useIsFocused();
  const active = useAppActive();
  const [controller] = useState(() => new FeedExposureController({ queue, surface }));

  useEffect(() => () => controller.dispose(), [controller]);
  useEffect(() => controller.startSession(), [controller, refreshGeneration]);
  useEffect(() => {
    const open = shown && focused && active;
    controller.setGate(open);
    if (!open) queue.flushNow();
  }, [controller, queue, shown, focused, active]);

  return controller.observe;
}
