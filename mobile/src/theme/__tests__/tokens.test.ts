import { renderHook, waitFor } from "@testing-library/react-native";
import { AccessibilityInfo } from "react-native";

import { palettes, useReducedMotion, type Palette } from "@/theme";

function luminance(hex: string): number {
  const channels = [1, 3, 5].map((index) => parseInt(hex.slice(index, index + 2), 16) / 255);
  const [r, g, b] = channels.map((value) =>
    value <= 0.03928 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4,
  );
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(foreground: string, background: string): number {
  const [light, dark] = [luminance(foreground), luminance(background)].sort((a, b) => b - a);
  return (light + 0.05) / (dark + 0.05);
}

// Node's fs is used directly; the app's TypeScript config carries no Node types.
const fs = jest.requireActual<{
  readFileSync(path: string, encoding: "utf8"): string;
  readdirSync(path: string, options: { recursive: true }): string[];
}>("fs");
const SRC = String(expect.getState().testPath).replace(/[\\/]theme[\\/]__tests__[\\/].*$/, "");
const DESIGN = fs.readFileSync(`${SRC}/../../docs/ux/phase-7/README.md`, "utf8");

/** The body rows of the approved table under one heading, as trimmed cells. */
function table(heading: string): string[][] {
  const section = DESIGN.split(`### ${heading}\n`)[1].split(/\n##+ /)[0];
  return section
    .split("\n")
    .filter((line) => line.startsWith("| `"))
    .map((line) =>
      line
        .split("|")
        .slice(1, -1)
        .map((cell) => cell.trim()),
    );
}

/** `position/support-soft` in the design is `positionSupportSoft` in the app. */
const role = (token: string) =>
  token
    .replace(/`/g, "")
    .replace(/[/-](.)/g, (_, letter: string) => letter.toUpperCase()) as keyof Palette;

describe("approved colors", () => {
  it.each([
    ["light", 1],
    ["dark", 2],
  ] as const)("uses exactly the documented %s palette", (scheme, column) => {
    const documented = table("Color").map((row) => [role(row[0]), row[column].replace(/`/g, "")]);
    expect(documented).toHaveLength(23);
    expect(palettes[scheme]).toEqual(Object.fromEntries(documented));
  });
});

it("starts the native splash screen on the canvas color of each theme", () => {
  const { expo } = JSON.parse(fs.readFileSync(`${SRC}/../app.json`, "utf8"));
  const plugin = expo.plugins.find((entry: unknown) => Array.isArray(entry));
  expect(plugin[0]).toBe("expo-splash-screen");
  expect(plugin[1].backgroundColor).toBe(palettes.light.bgCanvas);
  expect(plugin[1].dark.backgroundColor).toBe(palettes.dark.bgCanvas);
  expect(expo.android.adaptiveIcon.backgroundColor).toBe(palettes.light.brandPrimary);
});

// WCAG 2.2 AA: 4.5:1 for text, 3:1 for borders and symbols that carry meaning.
describe.each([
  ["light", 3],
  ["dark", 4],
] as const)("%s contrast", (scheme, column) => {
  const pairs = table("Contrast").map((row) => ({
    pair: `${row[0]} on ${row[1]}`,
    ratio: contrast(palettes[scheme][role(row[0])], palettes[scheme][role(row[1])]),
    minimum: Number(row[2]),
    documented: row[column],
  }));

  it("covers every documented pair", () => expect(pairs).toHaveLength(56));

  it.each(pairs)("$pair matches the design and its minimum", (entry) => {
    const { pair, ratio, minimum, documented } = entry;
    expect(Math.floor(ratio * 100) / 100).toBeCloseTo(Number(documented.replace("*", "")), 5);
    // The coral dot is decorative: always beside text, never the only sign.
    if (documented.endsWith("*")) expect(pair).toMatch(/^`brand\/pulse`/);
    else expect(ratio).toBeGreaterThanOrEqual(minimum);
  });
});

describe("source files", () => {
  const files = fs
    .readdirSync(SRC, { recursive: true })
    .filter((file) => /\.tsx?$/.test(file) && !/__tests__|^theme[\\/]/.test(file))
    .map((file) => ({ file, code: fs.readFileSync(`${SRC}/${file}`, "utf8") }));

  it("name color roles, never raw values", () => {
    const RAW = /["'`]#[0-9a-f]{3,8}["'`]|\b(?:rgb|hsl)a?\(|[cC]olor: ?["'](?!transparent)/i;
    expect(files.filter(({ code }) => RAW.test(code)).map(({ file }) => file)).toEqual([]);
  });

  it("never stop text from following the system size", () => {
    const FIXED = /allowFontScaling|maxFontSizeMultiplier|adjustsFontSizeToFit/;
    expect(files.filter(({ code }) => FIXED.test(code)).map(({ file }) => file)).toEqual([]);
  });

  it("draw icons, never emoji or text characters", () => {
    const GLYPH = /[\p{Extended_Pictographic}\u2190-\u21ff\u2500-\u27bf]/u;
    expect(files.filter(({ code }) => GLYPH.test(code)).map(({ file }) => file)).toEqual([]);
  });

  it("keep the serif for the titles of Stories", () => {
    const serif = files.filter(({ code }) => /variant="(?:storyTitle|cardTitle)"/.test(code));
    expect(serif.map(({ file }) => file).sort()).toEqual([
      "features/feed/StoryCard.tsx",
      "features/stories/StoryScreens.tsx",
    ]);
  });
});

describe("useReducedMotion", () => {
  it("follows the platform setting and its changes", async () => {
    let notify: (value: boolean) => void = () => undefined;
    jest.spyOn(AccessibilityInfo, "isReduceMotionEnabled").mockResolvedValue(true);
    jest.spyOn(AccessibilityInfo, "addEventListener").mockImplementation((_event, handler) => {
      notify = handler as unknown as (value: boolean) => void;
      return { remove: jest.fn() } as never;
    });

    const { result } = await renderHook(() => useReducedMotion());

    await waitFor(() => expect(result.current).toBe(true));
    await waitFor(() => {
      notify(false);
      expect(result.current).toBe(false);
    });
  });
});
