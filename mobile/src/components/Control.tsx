import { useState, type ReactNode } from "react";
import {
  Pressable,
  StyleSheet,
  type PressableProps,
  type StyleProp,
  type ViewStyle,
} from "react-native";

import { MIN_TOUCH_TARGET, useTheme } from "@/theme";

export interface ControlProps extends Omit<PressableProps, "style" | "children"> {
  style?: StyleProp<ViewStyle>;
  children: ReactNode;
}

/**
 * Android draws its own square focus highlight over a view whose background has
 * no focus state. A ripple has one, so this invisible ripple leaves only the ring.
 */
const NO_SYSTEM_HIGHLIGHT = { color: "transparent" } as const;

/** The focus ring, outside the control so it shows on any fill and moves nothing. */
export function useFocusRing(focused: boolean): ViewStyle | null {
  const { colors } = useTheme();
  return focused
    ? {
        outlineColor: colors.brandPrimary,
        outlineOffset: 2,
        outlineStyle: "solid",
        outlineWidth: 2,
      }
    : null;
}

/**
 * What every pressable part shares: the minimum touch target, the pressed and
 * inactive looks, and the focus ring. It draws nothing else; the caller gives
 * the role, the name and the shape.
 */
export function Control({ style, disabled, onBlur, onFocus, ...props }: ControlProps) {
  const [focused, setFocused] = useState(false);
  const ring = useFocusRing(focused);
  return (
    <Pressable
      {...props}
      android_ripple={NO_SYSTEM_HIGHLIGHT}
      disabled={disabled}
      onBlur={(event) => {
        setFocused(false);
        onBlur?.(event);
      }}
      onFocus={(event) => {
        setFocused(true);
        onFocus?.(event);
      }}
      style={({ pressed }) => [
        styles.target,
        style,
        pressed && styles.pressed,
        disabled && styles.inactive,
        ring,
      ]}
    />
  );
}

const styles = StyleSheet.create({
  target: { minHeight: MIN_TOUCH_TARGET, minWidth: MIN_TOUCH_TARGET },
  pressed: { opacity: 0.7 },
  inactive: { opacity: 0.5 },
});
