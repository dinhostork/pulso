import { Text, type TextProps } from "react-native";

import { useTheme, type TypographyVariant } from "@/theme";

export type TextTone = "primary" | "secondary" | "tertiary" | "brand" | "danger";

export interface AppTextProps extends TextProps {
  variant?: TypographyVariant;
  tone?: TextTone;
}

const TONE_COLOR = {
  primary: "textPrimary",
  secondary: "textSecondary",
  tertiary: "textTertiary",
  brand: "brandPrimary",
  danger: "statusDanger",
} as const;

const HEADERS: readonly TypographyVariant[] = ["storyTitle", "cardTitle", "screenTitle"];

/**
 * Plain-text rendering with scalable type. Publication strings are passed as
 * children and never interpreted as markup. Titles are exposed to screen
 * readers as headers. `storyTitle` and `cardTitle` are the serif variants: only
 * for the title of a Story, never for the interface or for what people write.
 */
export function AppText({ variant = "body", tone = "primary", style, ...props }: AppTextProps) {
  const { colors, typography } = useTheme();
  return (
    <Text
      accessibilityRole={HEADERS.includes(variant) ? "header" : undefined}
      {...props}
      style={[typography[variant], { color: colors[TONE_COLOR[tone]] }, style]}
    />
  );
}
