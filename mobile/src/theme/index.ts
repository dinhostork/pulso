import { createContext, useContext, useEffect, useState } from "react";
import { AccessibilityInfo, useColorScheme } from "react-native";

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

/** Shows one part of the tree in a given theme; only the component gallery sets it. */
export const SchemeOverride = createContext<ColorScheme | null>(null);

export function useTheme(): Theme {
  const system: ColorScheme = useColorScheme() === "dark" ? "dark" : "light";
  const scheme = useContext(SchemeOverride) ?? system;
  const typography = useTypography();
  return { scheme, colors: palettes[scheme], typography };
}

/** Follows the platform "reduce motion" setting; screens drop transitions when it is on. */
export function useReducedMotion(): boolean {
  const [reduced, setReduced] = useState(false);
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
