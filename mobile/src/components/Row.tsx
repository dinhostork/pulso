import { StyleSheet, View } from "react-native";

import { spacing, useTheme } from "@/theme";

import { AppText } from "./AppText";
import { Control } from "./Control";
import { Icon, type IconName } from "./Icon";

/**
 * One destination or action of a menu. `danger` is for leaving or deleting: it has
 * no chevron, because it opens nothing. `last` drops the divider.
 */
export function MenuRow({
  icon,
  label,
  detail,
  onPress,
  tone = "neutral",
  last = false,
  disabled = false,
  testID,
}: {
  icon: IconName;
  label: string;
  detail?: string;
  onPress: () => void;
  tone?: "neutral" | "danger";
  last?: boolean;
  disabled?: boolean;
  testID?: string;
}) {
  const { colors } = useTheme();
  const danger = tone === "danger";
  return (
    <Control
      accessibilityLabel={label}
      accessibilityRole="button"
      accessibilityState={{ disabled }}
      accessibilityValue={detail ? { text: detail } : undefined}
      disabled={disabled}
      onPress={onPress}
      style={[
        styles.menu,
        last ? null : { borderBottomWidth: 1, borderBottomColor: colors.borderSubtle },
      ]}
      testID={testID}
    >
      <Icon color={danger ? "statusDanger" : "textPrimary"} name={icon} />
      <View style={styles.fill}>
        <AppText tone={danger ? "danger" : "primary"} variant="label">
          {label}
        </AppText>
        {detail ? (
          <AppText tone="secondary" variant="caption">
            {detail}
          </AppText>
        ) : null}
      </View>
      {danger ? null : <Icon name="chevron-right" />}
    </Control>
  );
}

/**
 * A line that leads somewhere, or, with `expanded`, opens what is below it. The
 * chevron is its sign: right for a link, down or up for a disclosure. `accessibilityLabel`
 * tells apart links that show the same words; it must start with `label`.
 */
export function LinkRow({
  label,
  accessibilityLabel = label,
  hint,
  onPress,
  expanded,
  testID,
}: {
  label: string;
  accessibilityLabel?: string;
  hint?: string;
  onPress: () => void;
  expanded?: boolean;
  testID?: string;
}) {
  const disclosure = expanded !== undefined;
  return (
    <Control
      accessibilityHint={hint}
      accessibilityLabel={accessibilityLabel}
      accessibilityRole={disclosure ? "button" : "link"}
      accessibilityState={disclosure ? { expanded } : undefined}
      onPress={onPress}
      style={styles.link}
      testID={testID}
    >
      <AppText style={styles.shrink} tone="brand" variant="label">
        {label}
      </AppText>
      <View style={expanded ? styles.up : undefined}>
        <Icon color="brandPrimary" name={disclosure ? "chevron-down" : "chevron-right"} />
      </View>
    </Control>
  );
}

const styles = StyleSheet.create({
  menu: {
    minHeight: 60,
    flexDirection: "row",
    alignItems: "center",
    gap: spacing[12],
    paddingVertical: spacing[8],
  },
  link: {
    alignSelf: "flex-start",
    flexDirection: "row",
    alignItems: "center",
    gap: spacing[4],
    paddingVertical: spacing[4],
  },
  fill: { flex: 1 },
  shrink: { flexShrink: 1 },
  up: { transform: [{ rotate: "180deg" }] },
});
