import { DURATION, REVEAL_STAGGER } from "@/motion/tokens";

const fs = jest.requireActual<{ readFileSync(path: string, encoding: "utf8"): string }>("fs");
const ROOT = String(expect.getState().testPath).replace(/[\\/]mobile[\\/].*$/, "");
const DESIGN = fs
  .readFileSync(`${ROOT}/docs/ux/phase-7/README.md`, "utf8")
  .split("## Motion and haptics")[1]
  .replace(/\s+/g, " ");

it("uses the documented durations", () => {
  const { fast, base, slow, reveal } = DURATION;
  expect(DESIGN).toContain(
    `\`fast\` ${fast}, \`base\` ${base}, \`slow\` ${slow} and \`reveal\` ${reveal} ms`,
  );
  const row = (moment: string) => DESIGN.split(`| ${moment}`)[1].split("|")[1];
  expect(row("Opening the app")).toContain(`${DURATION.opening} ms`);
  expect(row("Save,")).toContain(`${DURATION.save} ms`);
  expect(row("End of the selection")).toContain(`${DURATION.endOfSelection} ms`);
  expect(row("Loading to content")).toContain(`${DURATION.loadingToContent} ms`);
  expect(row("Pulse bars grow")).toContain(`${REVEAL_STAGGER} ms between rows`);
});
