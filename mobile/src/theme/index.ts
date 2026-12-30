import { useEffect, useState } from "react";
import { AccessibilityInfo, useColorScheme } from "react-native";
import { useReducedMotion as useReducedMotionAtStart } from "react-native-reanimated";

import { useTypography } from "./ThemeFonts";
import { palettes, type ColorScheme, type Palette } from "./tokens";
import type { Typography } from "./typography";

export { ThemeFonts } from "./ThemeFonts";
export * from "./tokens";
export { typeScale, type TypographyVariant } from "./typography";

export interface Theme {
  scheme: ColorScheme;
  colors: Palette;
  typography: Typography;
}

export function useTheme(): Theme {
  const scheme: ColorScheme = useColorScheme() === "dark" ? "dark" : "light";
  const typography = useTypography();
  return { scheme, colors: palettes[scheme], typography };
}

/**
 * Follows the platform "reduce motion" setting; screens drop transitions when it is
 * on. React Native only answers later, so the first frame uses the value that
 * Reanimated read when the app started.
 */
export function useReducedMotion(): boolean {
  const [reduced, setReduced] = useState(useReducedMotionAtStart());
  useEffect(() => {
    let active = true;
    AccessibilityInfo.isReduceMotionEnabled()
      .then((value) => {
        if (active) setReduced(value);
      })
      .catch(() => undefined);
    const subscription = AccessibilityInfo.addEventListener("reduceMotionChanged", setReduced);
    return () => {
      active = false;
      subscription.remove();
    };
  }, []);
  return reduced;
}
