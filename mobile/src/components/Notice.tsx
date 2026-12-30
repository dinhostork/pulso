import type { ReactNode } from "react";
import { StyleSheet, View } from "react-native";

import { radius, spacing, useTheme, type Palette } from "@/theme";

import { AppText } from "./AppText";
import { Icon, type IconName } from "./Icon";

export type NoticeTone = "neutral" | "quiet" | "brand" | "danger";

const TONE = {
  neutral: { background: "bgSurface", border: "borderSubtle", icon: "textSecondary" },
  quiet: { background: "bgSunken", border: "borderSubtle", icon: "textSecondary" },
  brand: { background: "brandSoft", border: "brandSoft", icon: "brandPrimary" },
  danger: { background: "bgSurface", border: "statusDanger", icon: "statusDanger" },
} as const satisfies Record<NoticeTone, Record<string, keyof Palette>>;

/**
 * A message inside a screen that keeps its content. The words carry the meaning;
 * the icon and the color only repeat it. `announce` is for a notice that appears
 * after an action: `polite` waits, `alert` interrupts. `children` are its actions.
 */
export function Notice({
  icon,
  title,
  message,
  tone = "neutral",
  announce,
  children,
  testID,
}: {
  icon: IconName;
  title?: string;
  message: string;
  tone?: NoticeTone;
  announce?: "polite" | "alert";
  children?: ReactNode;
  testID?: string;
}) {
  const { colors } = useTheme();
  const { background, border, icon: iconColor } = TONE[tone];
  return (
    <View
      style={[styles.notice, { backgroundColor: colors[background], borderColor: colors[border] }]}
      testID={testID}
    >
      <Icon color={iconColor} name={icon} />
      <View style={styles.content}>
        <View>
          {title ? <AppText variant="label">{title}</AppText> : null}
          <AppText
            accessibilityLiveRegion={
              announce === "alert" ? "assertive" : announce === "polite" ? "polite" : undefined
            }
            accessibilityRole={announce === "alert" ? "alert" : undefined}
          >
            {message}
          </AppText>
        </View>
        {children}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  notice: {
    flexDirection: "row",
    gap: spacing[12],
    paddingHorizontal: spacing[16],
    paddingVertical: spacing[12],
    borderWidth: 1,
    borderRadius: radius.md,
  },
  content: { flex: 1, gap: spacing[12] },
});
