import { StyleSheet, View } from "react-native";
import Svg, { Circle, Path, Rect } from "react-native-svg";

import type { PositionValue } from "@/api/types";
import { radius, spacing, useTheme } from "@/theme";

import { AppText } from "./AppText";
import { POSITIONS } from "./positions";

function Shape({ position, color }: { position: PositionValue; color: string }) {
  switch (position) {
    case "SUPPORT":
      return <Circle cx={8} cy={8} fill={color} r={6} />;
    case "OPPOSE":
      return <Rect fill={color} height={11} rx={2} width={11} x={2.5} y={2.5} />;
    case "PARTIAL":
      return (
        <>
          <Circle cx={8} cy={8} fill="none" r={5.25} stroke={color} strokeWidth={1.5} />
          <Path d="M8 2.75a5.25 5.25 0 0 1 0 10.5z" fill={color} />
        </>
      );
    case "UNDECIDED":
      return <Circle cx={8} cy={8} fill="none" r={5} stroke={color} strokeWidth={2} />;
  }
}

/**
 * The shape of a position: circle, square, half circle or ring. It is hidden from
 * screen readers and always stands beside the name, so neither the color nor the
 * shape is ever the only sign.
 */
export function PositionMarker({
  position,
  size = 16,
}: {
  position: PositionValue;
  size?: number;
}) {
  const { colors } = useTheme();
  return (
    <View aria-hidden testID={`position-marker-${position}`}>
      <Svg height={size} viewBox="0 0 16 16" width={size}>
        <Shape color={colors[POSITIONS[position].accent]} position={position} />
      </Svg>
    </View>
  );
}

/** What a person does, beside an author or on a Perspective: "Supports". */
export function PositionTag({ position }: { position: PositionValue }) {
  const { colors } = useTheme();
  const { does, accent, soft } = POSITIONS[position];
  return (
    <View style={[styles.tag, { backgroundColor: colors[soft] }]}>
      <PositionMarker position={position} size={14} />
      <AppText style={[styles.text, { color: colors[accent] }]} variant="smallLabel">
        {does}
      </AppText>
    </View>
  );
}

const styles = StyleSheet.create({
  tag: {
    alignSelf: "flex-start",
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    paddingHorizontal: spacing[12],
    paddingVertical: spacing[4],
    borderRadius: radius.lg,
  },
  text: { flexShrink: 1 },
});
