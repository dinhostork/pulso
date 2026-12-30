import type { ReactNode } from "react";
import { StyleSheet, type StyleProp, type ViewStyle } from "react-native";
import Animated, { useAnimatedStyle } from "react-native-reanimated";

import { useProgress } from "./progress";
import { DURATION } from "./tokens";

/**
 * The selected look of a control, drawn over the plain one: it fills in when
 * `selected` turns on and leaves faster when it turns off. It is only a look: the
 * control itself carries the state, the name and the tap. `save` settles like a
 * spring, only for a confirmed save.
 */
export function Selected({
  selected,
  kind = "mark",
  style,
  children,
  testID,
}: {
  selected: boolean;
  kind?: "mark" | "save";
  style?: StyleProp<ViewStyle>;
  children?: ReactNode;
  testID?: string;
}) {
  const save = kind === "save";
  const on = selected ? 1 : 0;
  const shown = useProgress(on, on, {
    duration: selected ? (save ? DURATION.save : DURATION.base) : DURATION.fast,
    spring: selected && save,
  });
  const smallest = save ? 0.6 : 0.97;
  const animated = useAnimatedStyle(() => ({
    opacity: Math.min(1, shown.get()),
    transform: [{ scale: smallest + (1 - smallest) * shown.get() }],
  }));
  return (
    <Animated.View
      aria-hidden
      pointerEvents="none"
      style={[StyleSheet.absoluteFill, style, animated]}
      testID={testID}
    >
      {children}
    </Animated.View>
  );
}
