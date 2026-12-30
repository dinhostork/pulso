import { StyleSheet } from "react-native";

import { radius, spacing, useTheme, type Palette } from "@/theme";

import { AppText } from "./AppText";
import { Control } from "./Control";
import { Icon, type IconName } from "./Icon";

export type ButtonVariant = "primary" | "secondary" | "danger" | "link";

export interface ButtonProps {
  label: string;
  onPress: () => void;
  variant?: ButtonVariant;
  /** Decorative, before the label. */
  icon?: IconName;
  /** Announced after the label, e.g. "Opens the publisher outside Pulso". */
  hint?: string;
  disabled?: boolean;
  busy?: boolean;
  /** Fill the parent's width instead of hugging the label. */
  stretch?: boolean;
  testID?: string;
}

const CONTENT_COLOR: Record<ButtonVariant, keyof Palette> = {
  primary: "brandOnPrimary",
  secondary: "textPrimary",
  danger: "bgSurface",
  link: "brandPrimary",
};

/**
 * The label wraps at large text sizes. Variants differ by shape (fill, outline,
 * underline), not by color alone; `danger` is only for the step that deletes, and
 * its label says so.
 */
export function Button({
  label,
  onPress,
  variant = "primary",
  icon,
  hint,
  disabled = false,
  busy = false,
  stretch = false,
  testID,
}: ButtonProps) {
  const { colors } = useTheme();
  const inactive = disabled || busy;
  const content = CONTENT_COLOR[variant];
  return (
    <Control
      accessibilityHint={hint}
      accessibilityLabel={label}
      accessibilityRole="button"
      accessibilityState={{ disabled: inactive, busy }}
      disabled={inactive}
      onPress={onPress}
      style={[
        styles.base,
        stretch ? styles.stretch : styles.hug,
        variant === "primary" && { backgroundColor: colors.brandPrimary },
        variant === "danger" && { backgroundColor: colors.statusDanger },
        variant === "secondary" && { borderColor: colors.borderStrong, borderWidth: 1.5 },
        variant === "link" && styles.bare,
      ]}
      testID={testID}
    >
      {icon ? <Icon color={content} name={icon} /> : null}
      <AppText
        style={[styles.label, { color: colors[content] }, variant === "link" && styles.link]}
        variant="label"
      >
        {label}
      </AppText>
    </Control>
  );
}

const styles = StyleSheet.create({
  base: {
    minHeight: 48,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: spacing[8],
    paddingHorizontal: spacing[20],
    paddingVertical: spacing[8],
    borderRadius: radius.md,
  },
  bare: { justifyContent: "flex-start", paddingHorizontal: 0 },
  hug: { alignSelf: "flex-start" },
  stretch: { alignSelf: "stretch" },
  label: { flexShrink: 1, textAlign: "center" },
  link: { textDecorationLine: "underline" },
});
