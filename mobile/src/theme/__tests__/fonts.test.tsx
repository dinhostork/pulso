import { render, screen } from "@testing-library/react-native";
import { useFonts } from "expo-font";
import * as SplashScreen from "expo-splash-screen";
import { Platform, StyleSheet } from "react-native";

import { AppText } from "@/components/AppText";
import { ThemeFonts } from "@/theme";

import { FONT_FILES, typeScale, typographyFor } from "../typography";

jest.mock("expo-font", () => ({ useFonts: jest.fn() }));
jest.mock("expo-splash-screen", () => ({ hide: jest.fn() }));

const fonts = jest.mocked(useFonts);
const hide = jest.mocked(SplashScreen.hide);

const app = () =>
  render(
    <ThemeFonts>
      <AppText variant="storyTitle">Storm closes port</AppText>
      <AppText>Refresh</AppText>
    </ThemeFonts>,
  );
const face = (text: string) => {
  const { fontFamily, fontWeight } = StyleSheet.flatten(screen.getByText(text).props.style);
  return { fontFamily, fontWeight };
};

beforeEach(() => hide.mockClear());

it("keeps the splash screen while the fonts load", async () => {
  fonts.mockReturnValue([false, null]);
  await app();
  expect(screen.queryByText("Refresh")).toBeNull();
  expect(hide).not.toHaveBeenCalled();
});

it("sets reporting in Newsreader and the interface in Inter", async () => {
  fonts.mockReturnValue([true, null]);
  await app();
  expect(face("Storm closes port").fontFamily).toBe("Newsreader_600SemiBold");
  expect(face("Refresh").fontFamily).toBe("Inter_400Regular");
  expect(hide).toHaveBeenCalledTimes(1);
});

it("opens with the system font when a font fails to load", async () => {
  fonts.mockReturnValue([false, new Error("corrupt file")]);
  await app();
  expect(face("Storm closes port")).toEqual({ fontFamily: undefined, fontWeight: "600" });
  expect(face("Refresh")).toEqual({ fontFamily: undefined, fontWeight: "400" });
  expect(hide).toHaveBeenCalledTimes(1);
});

it("ships only the font files that a text variant uses", () => {
  const used = Object.values(typographyFor(true, 1)).map(({ fontFamily }) => fontFamily);
  expect(new Set(used)).toEqual(new Set(Object.keys(FONT_FILES)));
});

it("keeps the same sizes with either font", () => {
  for (const name of Object.keys(typeScale) as (keyof typeof typeScale)[]) {
    const { fontSize, lineHeight } = typeScale[name];
    expect(typographyFor(true, 1)[name]).toMatchObject({ fontSize, lineHeight });
    expect(typographyFor(false, 1)[name]).toMatchObject({ fontSize, lineHeight });
  }
});

it("lets the font set the height of enlarged titles on Android, which would cut them", () => {
  const { OS } = Platform;
  try {
    Platform.OS = "android";
    expect(typographyFor(true, 1.3).screenTitle.lineHeight).toBe(28);
    expect(typographyFor(true, 2).screenTitle.lineHeight).toBeUndefined();
    expect(typographyFor(true, 2).body.lineHeight).toBe(22);
    Platform.OS = "ios";
    expect(typographyFor(true, 2).screenTitle.lineHeight).toBe(28);
  } finally {
    Platform.OS = OS;
  }
});
