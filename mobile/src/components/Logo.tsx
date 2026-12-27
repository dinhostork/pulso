import { View } from "react-native";
import Svg, { Circle, G, Path, Rect } from "react-native-svg";

import { useTheme } from "@/theme";

import { WORDMARK } from "../../assets/brand/wordmark";

/** The symbol is drawn on a 48-unit square; the full logo sets the word beside it. */
const WORD = { x: 58, y: 10.8, scale: 0.336 };
const WIDTH = { symbol: 48, full: WORD.x + WORDMARK.width * WORD.scale };

/**
 * The Pulso mark: three bars and the coral dot, alone or with the wordmark.
 * It is one image named "Pulso" for screen readers. Beside a title that says it
 * already, pass `decorative`.
 */
export function Logo({
  variant = "full",
  height = 32,
  decorative = false,
}: {
  variant?: "symbol" | "full";
  height?: number;
  decorative?: boolean;
}) {
  const { colors } = useTheme();
  const width = WIDTH[variant];
  const access = decorative
    ? ({ "aria-hidden": true } as const)
    : ({ accessible: true, accessibilityLabel: "Pulso", accessibilityRole: "image" } as const);
  return (
    <View {...access} testID={`logo-${variant}`}>
      <Svg height={height} viewBox={`0 0 ${width} 48`} width={(height * width) / 48}>
        <G fill={colors.brandPrimary}>
          <Rect height={15} rx={3.375} width={6.75} x={4.5} y={16.5} />
          <Rect height={33} rx={3.375} width={6.75} x={15} y={7.5} />
          <Rect height={22.5} rx={3.375} width={6.75} x={25.5} y={12.75} />
        </G>
        <Circle cx={39.75} cy={24} fill={colors.brandPulse} r={4.5} />
        {variant === "full" ? (
          <Path
            d={WORDMARK.path}
            fill={colors.textPrimary}
            transform={`translate(${WORD.x} ${WORD.y}) scale(${WORD.scale})`}
          />
        ) : null}
      </Svg>
    </View>
  );
}
