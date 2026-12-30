import type { StyleProp, ViewStyle } from "react-native";
import Animated, { useAnimatedStyle } from "react-native-reanimated";

import { useProgress } from "./progress";
import { DURATION, REVEAL_STAGGER } from "./tokens";

/**
 * A bar that grows from the left to the width in its `style`. Rows of the same
 * chart pass their `index`. It moves once, when it is mounted, so put the number
 * beside it and never inside: the number must be readable from the first frame.
 */
export function GrowX({
  index = 0,
  from = 0,
  duration = DURATION.reveal,
  style,
  testID,
}: {
  index?: number;
  /** The share of the final width where it starts, from 0 to 1. */
  from?: number;
  duration?: number;
  style?: StyleProp<ViewStyle>;
  testID?: string;
}) {
  const grown = useProgress(from, 1, { delay: index * REVEAL_STAGGER, duration });
  const animated = useAnimatedStyle(() => ({ transform: [{ scaleX: grown.get() }] }));
  return (
    <Animated.View style={[style, { transformOrigin: "left center" }, animated]} testID={testID} />
  );
}
