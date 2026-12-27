import { usePreventRemove } from "expo-router/react-navigation";
import { useEffect, useState } from "react";
import { StyleSheet } from "react-native";

import { MIN_TOUCH_TARGET, radius, spacing, useTheme } from "@/theme";

export function useInputStyle() {
  const { colors, typography } = useTheme();
  return [
    styles.input,
    typography.body,
    { color: colors.textPrimary, borderColor: colors.borderStrong },
  ];
}

/**
 * Defer a confirmed navigation until the navigator sees an unblocked render, and
 * then one frame more. Unblocking changes the native header; when the screen is
 * replaced in that same frame, react-native-screens updates the header of a
 * removed screen and Android closes the app (#142). A screen that prevents its
 * removal stops doing so while `leaving`.
 */
export function useDeparture() {
  const [departure, setDeparture] = useState<(() => void) | null>(null);
  useEffect(() => {
    if (!departure) return;
    const frame = requestAnimationFrame(() => departure());
    return () => cancelAnimationFrame(frame);
  }, [departure]);
  return {
    leaving: departure !== null,
    depart: (navigate: () => void) => setDeparture(() => navigate),
  };
}

/** Keep the reader on the screen during a write; returns how to leave after it. */
export function useStayDuringWrite(busy: boolean) {
  const { leaving, depart } = useDeparture();
  usePreventRemove(busy && !leaving, () => {});
  return depart;
}

const styles = StyleSheet.create({
  input: {
    borderWidth: 1,
    borderRadius: radius.md,
    minHeight: MIN_TOUCH_TARGET,
    padding: spacing[8],
  },
});
