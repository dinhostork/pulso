import { Platform } from "react-native";

/**
 * The approved tokens of docs/ux/phase-7/README.md. Screens name roles
 * ("textSecondary", "brandPrimary"), never raw colors, so contrast is checked
 * once (see theme/__tests__/tokens.test.ts) for both color schemes.
 */

export type ColorScheme = "light" | "dark";

export interface Palette {
  /** Screens with facts. */
  bgCanvas: string;
  /** Cards, fields and bars. */
  bgSurface: string;
  /** Strips and quiet notices. */
  bgSunken: string;
  /** Screens with discussion. */
  bgDiscussion: string;
  textPrimary: string;
  textSecondary: string;
  /** Dates and hints. */
  textTertiary: string;
  /** Dividers and card outlines. Below 3:1, so it never carries meaning. */
  borderSubtle: string;
  /** Limits of fields and controls. */
  borderStrong: string;
  /** Primary action, links, selection and focus. */
  brandPrimary: string;
  brandOnPrimary: string;
  /** Selected background. */
  brandSoft: string;
  /** The coral dot. Below 3:1 on light: decorative, and only beside text. */
  brandPulse: string;
  positionSupport: string;
  positionSupportSoft: string;
  positionOppose: string;
  positionOpposeSoft: string;
  positionPartial: string;
  positionPartialSoft: string;
  positionUndecided: string;
  positionUndecidedSoft: string;
  statusDanger: string;
  /** The label of text written by the system. */
  statusSystem: string;
}

export const palettes: Record<ColorScheme, Palette> = {
  light: {
    bgCanvas: "#FAFAF7",
    bgSurface: "#FFFFFF",
    bgSunken: "#F1F1EC",
    bgDiscussion: "#FBF5EC",
    textPrimary: "#14161F",
    textSecondary: "#4A4F5C",
    textTertiary: "#666B7A",
    borderSubtle: "#E3E3DD",
    borderStrong: "#838893",
    brandPrimary: "#3730A3",
    brandOnPrimary: "#FFFFFF",
    brandSoft: "#ECEDFF",
    brandPulse: "#FF5A4E",
    positionSupport: "#0F766E",
    positionSupportSoft: "#E3F3F1",
    positionOppose: "#A94D08",
    positionOpposeSoft: "#FBEEDF",
    positionPartial: "#6D28D9",
    positionPartialSoft: "#F0EAFD",
    positionUndecided: "#5B6577",
    positionUndecidedSoft: "#ECEFF4",
    statusDanger: "#B3261E",
    statusSystem: "#5B5F6B",
  },
  dark: {
    bgCanvas: "#0E0F13",
    bgSurface: "#171920",
    bgSunken: "#1F222B",
    bgDiscussion: "#1E1C17",
    textPrimary: "#ECEDF1",
    textSecondary: "#B5B9C4",
    textTertiary: "#8E93A2",
    borderSubtle: "#2A2D37",
    borderStrong: "#7A7F8C",
    brandPrimary: "#A5B4FC",
    brandOnPrimary: "#13154A",
    brandSoft: "#23264A",
    brandPulse: "#FF7A6E",
    positionSupport: "#5EEAD4",
    positionSupportSoft: "#10302D",
    positionOppose: "#FDBA74",
    positionOpposeSoft: "#33240F",
    positionPartial: "#C4B5FD",
    positionPartialSoft: "#261E3D",
    positionUndecided: "#CBD5E1",
    positionUndecidedSoft: "#232832",
    statusDanger: "#FF8A80",
    statusSystem: "#A9AEBB",
  },
};

/** Named by value, so a step can never silently mean another size. */
export const spacing = { 4: 4, 8: 8, 12: 12, 16: 16, 20: 20, 24: 24, 32: 32, 40: 40 } as const;

export const radius = { sm: 6, md: 12, lg: 20, pill: 999 } as const;

/** Minimum logical size of every touch target: 44×44, and 48×48 on Android. */
export const MIN_TOUCH_TARGET = Platform.OS === "android" ? 48 : 44;
