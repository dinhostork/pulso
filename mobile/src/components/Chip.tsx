import type { ReactNode } from "react";
import { StyleSheet, View } from "react-native";

import type { PositionValue } from "@/api/types";
import { spacing, useTheme } from "@/theme";

import { AppText } from "./AppText";
import { Control } from "./Control";
import { PositionMarker } from "./Position";
import { POSITIONS } from "./positions";

/** The filters of one list, as tabs: one is always selected. */
export function ChipGroup({ label, children }: { label: string; children: ReactNode }) {
  return (
    <View accessibilityLabel={label} accessibilityRole="tablist" style={styles.group}>
      {children}
    </View>
  );
}

/** One filter. With `position` it carries the marker and name of a position. */
export function Chip({
  selected,
  onPress,
  ...content
}: {
  selected: boolean;
  onPress: () => void;
} & ({ label: string; position?: undefined } | { position: PositionValue; label?: undefined })) {
  const { colors, typography } = useTheme();
  const { position } = content;
  const label = position ? POSITIONS[position].name : content.label;
  const { fontFamily, fontWeight } = typography.label;
  return (
    <Control
      accessibilityLabel={label}
      accessibilityRole="tab"
      accessibilityState={{ selected }}
      onPress={onPress}
      style={[
        styles.chip,
        { backgroundColor: colors.bgSurface, borderColor: colors.borderStrong },
        selected && styles.selected,
        selected && { backgroundColor: colors.brandSoft, borderColor: colors.brandPrimary },
      ]}
    >
      {position ? <PositionMarker position={position} size={14} /> : null}
      <AppText
        style={[styles.label, selected && { fontFamily, fontWeight }]}
        tone={selected ? "brand" : "primary"}
        variant="smallLabel"
      >
        {label}
      </AppText>
    </Control>
  );
}

const styles = StyleSheet.create({
  group: { flexDirection: "row", flexWrap: "wrap", gap: spacing[8] },
  chip: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 6,
    borderWidth: 1.5,
    borderRadius: 24,
    paddingHorizontal: 14.5,
    paddingVertical: 4.5,
  },
  selected: { borderWidth: 2, paddingHorizontal: 14, paddingVertical: 4 },
  label: { flexShrink: 1 },
});
