/**
 * The Phase 5 loop through the mocked HTTP boundary (#100). Every engine payload
 * is `engine-loop.json`, which the backend suite
 * `tests/opinions/test_opinion_engine_loop.py` produces with the real services.
 */
import { fireEvent, screen, waitFor, within } from "expo-router/testing-library";

import { decodePerspective, decodePerspectiveMemberPage, decodePulse } from "@/api/decoders";
import { opinionCoreFixtures } from "@/test-utils/opinionFixtures";
import { json, readingProduct, renderReadingApp, storedSession } from "@/test-utils/readingApp";

import loop from "../../../../docs/contracts/opinion-engine/engine-loop.json";

jest.mock("expo-crypto", () => ({
  randomUUID: () => jest.requireActual("node:crypto").randomUUID(),
}));

const { corpus, harbor } = loop;
const EMPTY = { results: [], next_cursor: null, ordering: "perspective_similarity_desc_v1" };

async function visitPulse(pulse: typeof corpus.pulse | typeof harbor.pulse) {
  const runtime = await storedSession(
    "reader",
    ({ path }) => {
      if (path === `/api/stories/${pulse.story_id}/pulse`) return json(pulse);
      if (path === `/api/perspectives/${harbor.perspective.id}`) return json(harbor.perspective);
      if (path === `/api/perspectives/${harbor.perspective.id}/opinions`)
        return json(harbor.members);
      if (path === `/api/perspectives/${harbor.counterpoint.id}`) return json(harbor.counterpoint);
      if (path === `/api/perspectives/${harbor.counterpoint.id}/opinions`) return json(EMPTY);
      if (path.endsWith("/participation")) return json(opinionCoreFixtures.participationNone);
      return readingProduct({ path } as Parameters<typeof readingProduct>[0]);
    },
    { reader: "Reader" },
  );
  return renderReadingApp(runtime, `/stories/${pulse.story_id}/pulse`);
}

it("decodes every server response unchanged", () => {
  for (const { pulse, perspective, members } of [corpus, harbor]) {
    expect(decodePulse(pulse)).toEqual(pulse);
    expect(decodePerspective(perspective)).toEqual(perspective);
    expect(decodePerspectiveMemberPage(members)).toEqual(members);
  }
  expect(decodePerspective(harbor.counterpoint)).toEqual(harbor.counterpoint);
});

it("shows percentages, every Perspective and what stayed ungrouped for the corpus Story", async () => {
  await visitPulse(corpus.pulse);
  expect(await screen.findByText("45 participants")).toBeTruthy();
  const support = corpus.pulse.distribution[0];
  expect(screen.getByTestId("pulse-distribution")).toHaveAccessibleName(
    new RegExp(`^Support ${support.count}, ${support.percent} percent;`),
  );
  const items = corpus.pulse.perspectives.by_position.flatMap((group) => group.items);
  expect(items).toHaveLength(2);
  for (const item of items) {
    const row = within(screen.getByTestId(`perspective-${item.id}`));
    expect(row.getByText(item.label_terms.join(" · "))).toBeTruthy();
    expect(row.getByText(`${item.member_count} Opinions`)).toBeTruthy();
    expect(row.queryByText("Has a counterpoint")).toBeNull();
  }
});

it("hides percentages below ten people and follows the counterpoint both ways", async () => {
  const app = await visitPulse(harbor.pulse);
  expect(await screen.findByText("9 participants")).toBeTruthy();
  expect(screen.queryByText(/%/)).toBeNull();
  const own = within(screen.getByTestId(`perspective-${harbor.perspective.id}`));
  expect(own.getByText("Has a counterpoint")).toBeTruthy();
  await fireEvent.press(own.getByRole("link", { name: /^Open Perspective/ }));

  const oppose = `/perspectives/${harbor.counterpoint.id}`;
  await fireEvent.press(
    await screen.findByRole("link", { name: /^Counterpoint: people who oppose/ }),
  );
  await waitFor(() => expect(app.pathname()).toBe(oppose));
  await fireEvent.press(
    await screen.findByRole("link", { name: /^Counterpoint: people who support/ }),
  );
  await waitFor(() => expect(app.pathname()).toBe(`/perspectives/${harbor.perspective.id}`));
});
