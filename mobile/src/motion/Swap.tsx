import { useEffect, useState, type ReactNode } from "react";
import { StyleSheet, View } from "react-native";
import Animated, { useAnimatedStyle } from "react-native-reanimated";

import { useReducedMotion } from "@/theme";

import { useProgress } from "./progress";
import { DURATION } from "./tokens";

interface Timing {
  enter: number;
  exit: number;
  /** Points that the new content rises while it enters. */
  rise: number;
}

function Layer({
  children,
  fill,
  first,
  leaving,
  timing,
}: {
  children: ReactNode;
  fill: boolean;
  first: boolean;
  leaving: boolean;
  timing: Timing;
}) {
  const shown = useProgress(first ? 1 : 0, leaving ? 0 : 1, {
    duration: leaving ? timing.exit : timing.enter,
  });
  const rise = leaving ? 0 : timing.rise;
  const animated = useAnimatedStyle(() => ({
    opacity: shown.get(),
    transform: [{ translateY: (1 - shown.get()) * rise }],
  }));
  return (
    <Animated.View
      aria-hidden={leaving}
      pointerEvents={leaving ? "none" : "auto"}
      style={[
        fill ? styles.fill : null,
        leaving ? styles.leaving : null,
        leaving && fill ? styles.bottom : null,
        animated,
      ]}
    >
      {children}
    </Animated.View>
  );
}

interface Shown {
  id: string;
  node: ReactNode;
}

function Swap({ id, children, fill = false, timing }: SwapProps & { timing: Timing }) {
  const reduced = useReducedMotion();
  const [firstId] = useState(id);
  const [moved, setMoved] = useState(false);
  const [current, setCurrent] = useState<Shown>({ id, node: children });
  const [leaving, setLeaving] = useState<Shown | null>(null);

  // The new content replaces the old one in this same render; only the look takes time.
  if (current.id !== id) {
    setMoved(true);
    setLeaving(current);
    setCurrent({ id, node: children });
  } else if (current.node !== children) {
    setCurrent({ id, node: children });
  }

  useEffect(() => {
    if (leaving === null) return;
    const timer = setTimeout(() => setLeaving(null), timing.exit);
    return () => clearTimeout(timer);
  }, [leaving, timing.exit]);

  const layers = leaving === null || reduced || leaving.id === id ? [] : [leaving];
  return (
    <View style={fill ? styles.fill : null}>
      {[...layers, { id, node: children }].map((layer) => (
        <Layer
          fill={fill}
          first={layer.id === firstId && !moved}
          key={layer.id}
          leaving={layer.id !== id}
          timing={timing}
        >
          {layer.node}
        </Layer>
      ))}
    </View>
  );
}

export interface SwapProps {
  /** Names the content: a new `id` is a new content, and the same one only updates. */
  id: string;
  children: ReactNode;
  /** Take the height of the parent, for a list or a whole screen. */
  fill?: boolean;
}

const CONTENT: Timing = {
  enter: DURATION.loadingToContent,
  exit: DURATION.loadingToContent,
  rise: 0,
};
const VIEW: Timing = { enter: DURATION.base, exit: DURATION.base, rise: 0 };
const PRESENCE: Timing = { enter: DURATION.base, exit: DURATION.fast, rise: 6 };

/**
 * One content fades into another in the same place. The new one answers taps and
 * screen readers at once; the old one stays for the fade, without either.
 * `content` is for loading to content, and `view` for a list that changes.
 */
export function CrossFade({
  kind = "content",
  ...props
}: SwapProps & { kind?: "content" | "view" }) {
  return <Swap {...props} timing={kind === "content" ? CONTENT : VIEW} />;
}

/**
 * Something leaves and what takes its place comes in, like a dismissed card and its
 * "Undo". With `null` as one of the contents, something only enters or only leaves.
 */
export function EnterExit(props: SwapProps) {
  return <Swap {...props} timing={PRESENCE} />;
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  leaving: { position: "absolute", top: 0, left: 0, right: 0 },
  bottom: { bottom: 0 },
});
