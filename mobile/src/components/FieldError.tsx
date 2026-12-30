import { useEffect } from "react";
import { AccessibilityInfo, Platform, StyleSheet, View } from "react-native";

import { AppText } from "./AppText";
import { Icon } from "./Icon";

/**
 * What is wrong with the field above it. It is announced when it appears or
 * changes: Android and the web do it from the live region, iOS has none.
 */
export function FieldError({ children }: { children: string }) {
  useEffect(() => {
    if (Platform.OS === "ios") AccessibilityInfo.announceForAccessibility(children);
  }, [children]);
  return (
    <View style={styles.row}>
      <Icon color="statusDanger" name="triangle-alert" size="sm" />
      <AppText
        accessibilityLiveRegion="assertive"
        accessibilityRole="alert"
        style={styles.text}
        tone="danger"
        variant="smallLabel"
      >
        {children}
      </AppText>
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: "row", gap: 6 },
  text: { flex: 1 },
});
