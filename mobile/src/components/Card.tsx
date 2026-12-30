import { StyleSheet, View, type ViewProps } from "react-native";

import { radius, spacing, useTheme } from "@/theme";

/** A surface that groups one thing. Its outline is decorative. */
export function Card({ style, ...props }: ViewProps) {
  const { colors } = useTheme();
  return (
    <View
      {...props}
      style={[
        styles.card,
        { backgroundColor: colors.bgSurface, borderColor: colors.borderSubtle },
        style,
      ]}
    />
  );
}

const styles = StyleSheet.create({
  card: { gap: spacing[12], padding: spacing[16], borderWidth: 1, borderRadius: radius.md },
});
