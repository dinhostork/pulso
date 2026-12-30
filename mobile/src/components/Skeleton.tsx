import { StyleSheet, View, type DimensionValue } from "react-native";

import { radius, spacing, useTheme } from "@/theme";

import { Card } from "./Card";

/**
 * One still block in the place of content that is loading. Set the width and the
 * height of what it replaces, and put it inside `LoadingState`, which has the label.
 */
export function Skeleton({
  width = "100%",
  height = 14,
}: {
  width?: DimensionValue;
  height?: number;
}) {
  const { colors } = useTheme();
  return <View style={[styles.block, { width, height, backgroundColor: colors.borderSubtle }]} />;
}

/** The shape of a card with a small line, a title, two lines of text and a foot. */
export function SkeletonCard() {
  const { colors } = useTheme();
  return (
    <Card>
      <Skeleton height={12} width="38%" />
      <Skeleton height={20} width="92%" />
      <Skeleton height={20} width="64%" />
      <Skeleton />
      <Skeleton width="86%" />
      <View style={[styles.rule, { backgroundColor: colors.borderSubtle }]} />
      <Skeleton height={12} width="34%" />
    </Card>
  );
}

const styles = StyleSheet.create({
  block: { borderRadius: radius.sm },
  rule: { height: 1, marginTop: spacing[4] },
});
