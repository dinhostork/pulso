import type { ReactNode } from "react";
import { StyleSheet, View } from "react-native";

import { spacing, useTheme } from "@/theme";

import { AppText } from "./AppText";

/** Names a part of a screen, for the eye and for screen readers. The bar is decorative. */
export function SectionHeading({ children }: { children: ReactNode }) {
  const { colors } = useTheme();
  return (
    <View style={styles.row}>
      <View style={[styles.bar, { backgroundColor: colors.brandPrimary }]} />
      <AppText accessibilityRole="header" style={styles.text} tone="secondary" variant="overline">
        {children}
      </AppText>
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: "row", alignItems: "center", gap: spacing[8] },
  bar: { width: 3, height: 14, borderRadius: 2 },
  text: { flexShrink: 1 },
});
