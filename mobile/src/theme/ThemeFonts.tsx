import { useFonts } from "expo-font";
import * as SplashScreen from "expo-splash-screen";
import { createContext, useContext, useEffect, type ReactNode } from "react";
import { useWindowDimensions } from "react-native";

import { FONT_FILES, typographyFor, type Typography } from "./typography";

const FontsLoaded = createContext(false);

/**
 * Holds the splash screen until the fonts are ready, so text never changes face
 * on screen. A font that fails to load opens the app with the system font: all
 * of it, never a mix.
 */
export function ThemeFonts({ children }: { children: ReactNode }) {
  const [loaded, error] = useFonts(FONT_FILES);
  const ready = loaded || error !== null;
  useEffect(() => {
    if (ready) SplashScreen.hide();
  }, [ready]);
  if (!ready) return null;
  return <FontsLoaded.Provider value={loaded}>{children}</FontsLoaded.Provider>;
}

export function useTypography(): Typography {
  return typographyFor(useContext(FontsLoaded), useWindowDimensions().fontScale);
}
