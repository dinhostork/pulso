import { StyleSheet, View } from "react-native";

import { radius, spacing, useTheme } from "@/theme";

import { AppText } from "./AppText";
import { Icon } from "./Icon";

export const SYSTEM_LABEL = "System label · not written by a person";

/** Marks text written by Pulso, never by a person. Only this tag has a dashed outline. */
export function SystemTag() {
  const { colors } = useTheme();
  return (
    <View style={[styles.tag, { borderColor: colors.statusSystem }]}>
      <Icon color="statusSystem" name="tag" size="sm" />
      <AppText style={[styles.text, { color: colors.statusSystem }]} variant="caption">
        {SYSTEM_LABEL}
      </AppText>
    </View>
  );
}

const styles = StyleSheet.create({
  tag: {
    alignSelf: "flex-start",
    flexDirection: "row",
    gap: 6,
    paddingHorizontal: spacing[8],
    paddingVertical: 3,
    borderWidth: 1,
    borderStyle: "dashed",
    borderRadius: radius.sm,
  },
  text: { flexShrink: 1 },
});
