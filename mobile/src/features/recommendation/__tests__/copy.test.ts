import { INTEREST_AREAS } from "@/api/types";
import { defaults } from "@/test-utils/preferencesServer";

import {
  AREA_LABELS,
  DATA_LICENCE_LINKS,
  DATA_LICENCES_TEXT,
  DISMISSED_TEXT,
  END_OF_SELECTION_TEXT,
  FOR_YOU_FAILED_TEXT,
  LINK_FAILED_TEXT,
  NO_SIGNALS_TEXT,
  NOT_DISMISSED_TEXT,
  NOT_UNDONE_TEXT,
  NOTICE_INTRO,
  NOTICE_SECTIONS,
  NOTICE_VERSION,
  PAUSED_TEXT,
  PAUSE_TEXT,
  REASON_TEXT,
  reasonText,
  RESET_TEXT,
  RESET_WHILE_PAUSED_TEXT,
  SELECTION_EXPIRED_TEXT,
  UPDATE_APP_TEXT,
} from "../copy";

// Node's fs is used directly; the app's TypeScript config carries no Node types.
const fs = jest.requireActual<{ readFileSync(path: string, encoding: "utf8"): string }>("fs");
const document = (path: string) =>
  fs.readFileSync(
    String(expect.getState().testPath).replace(/mobile[\\/]src[\\/].*$/, path),
    "utf8",
  );
const UX = document("docs/ux/README.md");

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
  const texts = [
    PAUSE_TEXT,
    RESET_TEXT,
    RESET_WHILE_PAUSED_TEXT,
    UPDATE_APP_TEXT,
    DISMISSED_TEXT,
    NOT_DISMISSED_TEXT,
    NOT_UNDONE_TEXT,
    NO_SIGNALS_TEXT,
    PAUSED_TEXT,
    FOR_YOU_FAILED_TEXT,
    END_OF_SELECTION_TEXT,
    SELECTION_EXPIRED_TEXT,
    DATA_LICENCES_TEXT,
    LINK_FAILED_TEXT,
  ];
  for (const text of texts) expect(UX).toContain(`"${text}"`);
});

it("attributes the training data as the licence record does", () => {
  const record = document("docs/licenses/deskdrop.md");
  expect(DATA_LICENCES_TEXT).toContain("Articles sharing and reading from CI&T Deskdrop");
  for (const { url } of DATA_LICENCE_LINKS) expect(record).toContain(url);
});

it("explains each reason in the documented general words", () => {
  for (const [reason, text] of Object.entries(REASON_TEXT))
    expect(UX).toContain(`| \`${reason}\` | "${text}" |`);
  expect(reasonText({ reason: "INTEREST_AREA", area: "HEALTH" })).toBe(
    "Close to your interest in Health",
  );
  expect(reasonText({ reason: "RECENT", area: null })).toBe("Recent");
  // Never a position, an Opinion or anything else a person nearby could learn from.
  expect(Object.values(REASON_TEXT).join(" ")).not.toMatch(
    /support|oppose|position|opinion|represents/i,
  );
});
