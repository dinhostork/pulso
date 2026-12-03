import { usePreventRemove } from "expo-router/react-navigation";
import { useEffect, useState } from "react";
import { StyleSheet } from "react-native";

import { MIN_TOUCH_TARGET, radius, spacing, typography, useTheme } from "@/theme";

export function useInputStyle() {
  const { colors } = useTheme();
  return [styles.input, { color: colors.text, borderColor: colors.border }];
}

/** Defer a confirmed navigation until the navigator sees an unblocked render. */
export function useStayDuringWrite(busy: boolean) {
  const [departure, setDeparture] = useState<(() => void) | null>(null);
  usePreventRemove(busy && departure === null, () => {});
  useEffect(() => {
    if (departure) departure();
  }, [departure]);
  return (navigate: () => void) => setDeparture(() => navigate);
}

const styles = StyleSheet.create({
  input: {
    borderWidth: 1,
    borderRadius: radius.md,
    minHeight: MIN_TOUCH_TARGET,
    padding: spacing.sm,
    fontSize: typography.body.fontSize,
  },
});
