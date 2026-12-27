import { render, screen, within } from "@testing-library/react-native";

import { LicencesScreen, paragraphs } from "../LicencesScreen";
import { LICENSED_WORKS } from "../works";

// Node's fs is used directly; the app's TypeScript config carries no Node types.
const fs = jest.requireActual<{
  readFileSync(path: string, encoding: "utf8"): string;
  readdirSync(path: string, options: { recursive: true }): string[];
}>("fs");
const MOBILE = String(expect.getState().testPath).replace(/[\\/]src[\\/].*$/, "");
const read = (path: string) => fs.readFileSync(`${MOBILE}/${path}`, "utf8");
const words = (text: string) =>
  text.split(/\s+/).filter((word) => word !== "" && !/^-+$/.test(word));

describe("licensed works", () => {
  it.each(LICENSED_WORKS)("$name has the exact text kept with its files", ({ text, file }) => {
    expect(text).toBe(read(file).replace(/^\n+|\n+$/g, ""));
  });

  it("lists every font and icon set in the assets", () => {
    const assets = fs.readdirSync(`${MOBILE}/assets`, { recursive: true });
    const folder = (file: string) => `assets/${file.replace(/[\\/][^\\/]+$/, "")}`;
    const listed = LICENSED_WORKS.map(({ file }) => file.replace(/\/[^/]+$/, "")).filter((path) =>
      path.startsWith("assets/"),
    );
    // A set is a folder with a font, a folder of icons, or one that holds a licence.
    const sets = assets.filter(
      (file) =>
        /\.(ttf|otf|woff2?)$/.test(file) ||
        /^icons[\\/][^\\/]+[\\/]/.test(file) ||
        /[\\/](OFL|LICEN[CS]E)[^\\/]*$/.test(file),
    );
    expect(new Set(sets.map(folder))).toEqual(new Set(listed));
  });

  it("is recorded in the licence document", () => {
    const record = read("../docs/licenses/fonts-and-icons.md");
    for (const { name } of LICENSED_WORKS) expect(record).toContain(`| ${name} |`);
  });
});

describe("LicencesScreen", () => {
  it("shows each work as a heading with its complete text", async () => {
    await render(<LicencesScreen />);
    expect(screen.getAllByRole("header")).toHaveLength(LICENSED_WORKS.length);
    for (const work of LICENSED_WORKS) {
      const section = within(screen.getByTestId(`licence-${work.name}`));
      expect(section.getByRole("header", { name: work.name })).toBeTruthy();
      const shown = section.getAllByText(/./).map((node) => [node.props.children].flat().join(""));
      expect(words(shown.join(" "))).toEqual(
        words(`${work.name} ${work.use} ${work.licence} ${work.text}`),
      );
    }
    expect(screen.getByText(/Copyright \(c\) 2013-present Cole Bemis/)).toBeTruthy();
  });

  it("joins the lines of a paragraph and keeps short lines apart", () => {
    const line = "This line is long enough to fill the column of the file,";
    expect(paragraphs(`PREAMBLE\n${line}\nand it goes on.\n\n----\nEND`)).toEqual([
      `PREAMBLE\n${line} and it goes on.`,
      "END",
    ]);
  });
});
