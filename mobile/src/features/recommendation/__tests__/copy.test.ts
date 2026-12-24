import { INTEREST_AREAS } from "@/api/types";
import { defaults } from "@/test-utils/preferencesServer";

import {
  AREA_LABELS,
  NOTICE_INTRO,
  NOTICE_SECTIONS,
  NOTICE_VERSION,
  PAUSE_TEXT,
  RESET_TEXT,
  RESET_WHILE_PAUSED_TEXT,
  UPDATE_APP_TEXT,
} from "../copy";

// Node's fs is used directly; the app's TypeScript config carries no Node types.
const fs = jest.requireActual<{ readFileSync(path: string, encoding: "utf8"): string }>("fs");
const UX = fs.readFileSync(
  String(expect.getState().testPath).replace(/mobile[\\/]src[\\/].*$/, "docs/ux/README.md"),
  "utf8",
);

const flat = (text: string) => text.replace(/\s+/g, " ").trim();

it("shows the documented notice word for word", () => {
  const section = UX.split("### Phase 6 notice")[1].split("### Phase 6 copy")[0];
  const documented = section
    .split("\n")
    .filter((line) => line.startsWith(">"))
    .map((line) => line.slice(1))
    .join("\n");
  const shown = [
    "**How For you works**",
    NOTICE_INTRO,
    ...NOTICE_SECTIONS.flatMap(({ title, items = [], text = "" }) => [
      `**${title}**`,
      ...items.map((item) => `- ${item}`),
      text,
    ]),
  ].join(" ");
  expect(flat(shown)).toBe(flat(documented));
});

it("has the text of the current notice version", () => {
  expect(NOTICE_VERSION).toBe(defaults.notice_version);
});

it("uses the documented labels and control texts", () => {
  for (const area of INTEREST_AREAS) expect(UX).toContain(`| \`${area}\` | ${AREA_LABELS[area]} |`);
  for (const text of [PAUSE_TEXT, RESET_TEXT, RESET_WHILE_PAUSED_TEXT, UPDATE_APP_TEXT])
    expect(UX).toContain(text);
});
