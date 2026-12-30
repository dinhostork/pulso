import { useEffect, useState, type ReactNode } from "react";
import { Platform, StyleSheet, View } from "react-native";
import Animated, { useAnimatedStyle } from "react-native-reanimated";
import Svg, { Path } from "react-native-svg";

import { useTheme } from "@/theme";

import { WORDMARK } from "../../assets/brand/wordmark";

import { useProgress } from "./progress";
import { DURATION } from "./tokens";

/**
 * The mark exactly where the native splash screen drew it: the width of app.json
 * and the shapes of assets/brand/splash-light.svg, on its 218.773-unit square.
 */
const WIDTH = Platform.OS === "ios" ? 219 : 192;
const UNIT = WIDTH / 218.773;
const SYMBOL = { x: 52.353, y: 9.363, scale: 2.3256 };
const WORD = { x: 40.741, y: 141.739, scale: 0.5023 };

const BARS = [
  { x: 4.5, y: 16.5, height: 15 },
  { x: 15, y: 7.5, height: 33 },
  { x: 25.5, y: 12.75, height: 22.5 },
] as const;
const DOT = { x: 35.25, y: 19.5, size: 9 };

/** The bars overlap, and the dot comes last; together they take `DURATION.opening`. */
const DOT_TIME = 160;
const BAR_STAGGER = 40;
const BAR_TIME = DURATION.opening - DOT_TIME;

const points = (units: number) => units * SYMBOL.scale * UNIT;
const box = (x: number, y: number, width: number, height: number) => ({
  left: SYMBOL.x * UNIT + points(x),
  top: SYMBOL.y * UNIT + points(y),
  width: points(width),
  height: points(height),
  borderRadius: points(Math.min(width, height) / 2),
});

function Bar({ index, animated }: { index: number; animated: boolean }) {
  const { colors } = useTheme();
  const bar = BARS[index];
  const grown = useProgress(animated ? 0.15 : 1, 1, {
    delay: index * BAR_STAGGER,
    duration: BAR_TIME,
  });
  const style = useAnimatedStyle(() => ({ transform: [{ scaleY: grown.get() }] }));
  return (
    <Animated.View
      style={[
        styles.shape,
        box(bar.x, bar.y, 6.75, bar.height),
        { backgroundColor: colors.brandPrimary },
        style,
      ]}
    />
  );
}

function Dot({ animated }: { animated: boolean }) {
  const { colors } = useTheme();
  const grown = useProgress(animated ? 0 : 1, 1, { delay: BAR_TIME, duration: DOT_TIME });
  const style = useAnimatedStyle(() => ({ transform: [{ scale: grown.get() }] }));
  return (
    <Animated.View
      style={[
        styles.shape,
        box(DOT.x, DOT.y, DOT.size, DOT.size),
        { backgroundColor: colors.brandPulse },
        style,
      ]}
    />
  );
}

let played = false;

/**
 * The opening of a cold start: the bars grow and the dot comes last, once. It only
 * dresses a wait that exists anyway: whoever shows it replaces it as soon as the
 * app is ready, in the middle of the movement or not. `children` say what is
 * happening, below the mark.
 */
export function Opening({ children }: { children: ReactNode }) {
  const { colors } = useTheme();
  const [animated] = useState(() => !played);
  useEffect(() => {
    played = true;
  }, []);
  return (
    <View style={[styles.screen, { backgroundColor: colors.bgCanvas }]}>
      <View accessibilityLabel="Pulso" accessibilityRole="image" accessible style={styles.mark}>
        {BARS.map((_, index) => (
          <Bar animated={animated} index={index} key={index} />
        ))}
        <Dot animated={animated} />
        <Svg
          height={WIDTH}
          style={StyleSheet.absoluteFill}
          viewBox="0 0 218.773 218.773"
          width={WIDTH}
        >
          <Path
            d={WORDMARK.path}
            fill={colors.textPrimary}
            transform={`translate(${WORD.x} ${WORD.y}) scale(${WORD.scale})`}
          />
        </Svg>
      </View>
      <View style={styles.below}>{children}</View>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, alignItems: "center", justifyContent: "center" },
  mark: { width: WIDTH, height: WIDTH },
  shape: { position: "absolute" },
  // Out of the flow, so the mark stays at the center of the window, like the splash.
  below: { position: "absolute", top: "50%", left: 0, right: 0, marginTop: WIDTH / 2 },
});
