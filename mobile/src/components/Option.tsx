import type { ReactNode } from "react";
import { StyleSheet, View } from "react-native";

import type { PositionValue } from "@/api/types";
import { radius, spacing, useTheme } from "@/theme";

import { AppText } from "./AppText";
import { Control } from "./Control";
import { FieldError } from "./FieldError";
import { Icon } from "./Icon";
import { PositionMarker } from "./Position";
import { POSITIONS } from "./positions";

/** A question and its options. `error` says what is missing, below them. */
export function OptionGroup({
  label,
  choice,
  error,
  children,
  testID,
}: {
  label: string;
  /** `one` announces a radio group; `many` is a set of independent checkboxes. */
  choice: "one" | "many";
  error?: string | null;
  children: ReactNode;
  testID?: string;
}) {
  return (
    <View
      accessibilityLabel={label}
      accessibilityRole={choice === "one" ? "radiogroup" : undefined}
      style={styles.group}
      testID={testID}
    >
      <AppText variant="label">{label}</AppText>
      {children}
      {error ? <FieldError>{error}</FieldError> : null}
    </View>
  );
}

/**
 * One option. Selection changes the icon, the weight of the text and the border,
 * besides the color. With `position` it carries the marker and name of a position.
 */
export function Option({
  choice,
  selected,
  onPress,
  disabled = false,
  testID,
  ...content
}: {
  choice: "one" | "many";
  selected: boolean;
  onPress: () => void;
  disabled?: boolean;
  testID?: string;
} & ({ label: string; position?: undefined } | { position: PositionValue; label?: undefined })) {
  const { colors } = useTheme();
  const { position } = content;
  const label = position ? POSITIONS[position].name : content.label;
  const accent = position ? POSITIONS[position].accent : "brandPrimary";
  const soft = position ? POSITIONS[position].soft : "brandSoft";
  const icon =
    choice === "one"
      ? selected
        ? "circle-dot"
        : "circle"
      : selected
        ? "square-check-big"
        : "square";
  return (
    <Control
      accessibilityLabel={label}
      accessibilityRole={choice === "one" ? "radio" : "checkbox"}
      accessibilityState={{ checked: selected, disabled }}
      disabled={disabled}
      onPress={onPress}
      style={[
        styles.option,
        { backgroundColor: colors.bgSurface, borderColor: colors.borderStrong },
        selected && styles.selected,
        selected && { backgroundColor: colors[soft], borderColor: colors[accent] },
      ]}
      testID={testID}
    >
      {position ? <PositionMarker position={position} size={20} /> : null}
      <AppText style={styles.label} variant={selected ? "label" : "body"}>
        {label}
      </AppText>
      <Icon color={selected ? accent : "borderStrong"} name={icon} />
    </Control>
  );
}

const styles = StyleSheet.create({
  group: { gap: spacing[8] },
  // The two borders and paddings add up alike, so selecting moves nothing.
  option: {
    minHeight: 52,
    flexDirection: "row",
    alignItems: "center",
    gap: spacing[12],
    borderWidth: 1.5,
    borderRadius: radius.md,
    paddingHorizontal: 14.5,
    paddingVertical: 8.5,
  },
  selected: { borderWidth: 2, paddingHorizontal: 14, paddingVertical: 8 },
  label: { flex: 1 },
});
