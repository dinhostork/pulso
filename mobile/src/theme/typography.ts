import { Platform, type TextStyle } from "react-native";

/**
 * One font file per weight. `fontWeight` is only for the system fallback: beside
 * a custom family it would make Android draw a false bold.
 */
const INTER = {
  400: "Inter_400Regular",
  500: "Inter_500Medium",
  600: "Inter_600SemiBold",
  700: "Inter_700Bold",
} as const;
const NEWSREADER = "Newsreader_600SemiBold";

type Weight = keyof typeof INTER;

/** What useFonts loads. Only the weights in use ship with the app. */
export const FONT_FILES = {
  [INTER[400]]: require("../../assets/fonts/inter/Inter_400Regular.ttf"),
  [INTER[500]]: require("../../assets/fonts/inter/Inter_500Medium.ttf"),
  [INTER[600]]: require("../../assets/fonts/inter/Inter_600SemiBold.ttf"),
  [INTER[700]]: require("../../assets/fonts/inter/Inter_700Bold.ttf"),
  [NEWSREADER]: require("../../assets/fonts/newsreader/Newsreader_600SemiBold.ttf"),
};

interface TypeRole {
  /** The serif says that the text is reporting; everything else is Inter. */
  serif?: true;
  weight: Weight;
  fontSize: number;
  lineHeight: number;
  letterSpacing?: number;
  textTransform?: "uppercase";
}

/**
 * Base sizes only. Text keeps `allowFontScaling`, so the platform's dynamic
 * text setting multiplies these; layouts must wrap rather than fix heights.
 */
export const typeScale = {
  /** The title of a Story on its own screen. */
  storyTitle: { serif: true, weight: 600, fontSize: 26, lineHeight: 32 },
  /** The title of a Story inside a card or a list. */
  cardTitle: { serif: true, weight: 600, fontSize: 20, lineHeight: 26 },
  screenTitle: { weight: 700, fontSize: 22, lineHeight: 28, letterSpacing: -0.22 },
  largeNumber: { weight: 700, fontSize: 32, lineHeight: 36, letterSpacing: -0.64 },
  bodyLarge: { weight: 400, fontSize: 16, lineHeight: 24 },
  body: { weight: 400, fontSize: 15, lineHeight: 22 },
  label: { weight: 600, fontSize: 15, lineHeight: 20 },
  smallLabel: { weight: 500, fontSize: 13, lineHeight: 18 },
  caption: { weight: 400, fontSize: 13, lineHeight: 18 },
  overline: {
    weight: 600,
    fontSize: 12,
    lineHeight: 16,
    letterSpacing: 0.72,
    textTransform: "uppercase",
  },
} as const satisfies Record<string, TypeRole>;

export type TypographyVariant = keyof typeof typeScale;
export type Typography = Record<TypographyVariant, TextStyle>;

/** Up to this scale, Android enlarges a title and its line height almost alike. */
const LINEAR_FONT_SCALE = 1.3;
const TITLE_SIZE = 20;

/**
 * Android 14 enlarges big sizes less than small ones, so a title's line height
 * grows less than its letters and cuts them. Then the font sets its own height.
 */
function resolve(fontsLoaded: boolean, enlarged: boolean): Typography {
  const entries = Object.entries(typeScale).map(([name, role]: [string, TypeRole]) => {
    const { serif, weight, lineHeight, ...size } = role;
    const style = enlarged && role.fontSize >= TITLE_SIZE ? size : { ...size, lineHeight };
    const face: TextStyle = fontsLoaded
      ? { fontFamily: serif ? NEWSREADER : INTER[weight] }
      : { fontWeight: `${weight}` };
    return [name, { ...style, ...face }];
  });
  return Object.fromEntries(entries) as Typography;
}

const typographies = {
  brand: { base: resolve(true, false), enlarged: resolve(true, true) },
  system: { base: resolve(false, false), enlarged: resolve(false, true) },
};

/** The approved typefaces, or the system font when they could not be loaded. */
export function typographyFor(fontsLoaded: boolean, fontScale: number): Typography {
  const enlarged = Platform.OS === "android" && fontScale > LINEAR_FONT_SCALE;
  return typographies[fontsLoaded ? "brand" : "system"][enlarged ? "enlarged" : "base"];
}
