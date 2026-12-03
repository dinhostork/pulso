import { screen } from "expo-router/testing-library";

import { decodeOpinion, decodeParticipation, decodeReplyPage } from "@/api/decoders";
import { PARTICIPATION, visitComposer } from "@/test-utils/opinionComposer";
import { HEADER, REPLIES, visitThread } from "@/test-utils/opinionThread";
import { json } from "@/test-utils/readingApp";

import loop from "../../../../docs/contracts/opinion-core/discussion-loop.json";

it("decodes and renders the server-observed outdated mark with the preserved reply", async () => {
  expect(decodeOpinion(loop.outdated)).toEqual(loop.outdated);
  expect(decodeReplyPage(loop.replies)).toEqual(loop.replies);
  await visitThread(({ path }) => {
    if (path === HEADER) return json(loop.outdated);
    if (path === REPLIES) return json(loop.replies);
  });
  expect(await screen.findByText(loop.outdated.body)).toBeTruthy();
  expect(await screen.findByText("Edited after you marked it")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Represents me" })).toBeSelected();
  expect(await screen.findByText(loop.replies.results[0].body)).toBeTruthy();
});

it.each([
  [loop.removed, "This Opinion was removed for breaking the community rules."],
  [loop.deleted, "This Opinion was deleted."],
] as const)(
  "renders a server-produced tombstone without reviving its text",
  async (tombstone, label) => {
    expect(decodeOpinion(tombstone)).toEqual(tombstone);
    await visitThread(({ path }) => {
      if (path === HEADER) return json(tombstone);
      if (path === REPLIES) return json(loop.replies);
    });
    expect(await screen.findByText(label)).toBeTruthy();
    expect(await screen.findByText(loop.replies.results[0].body)).toBeTruthy();
    expect(screen.queryByLabelText("Write a reply")).toBeNull();
    expect(screen.queryByText(loop.outdated.body)).toBeNull();
  },
);

it("renders the private removed state without exposing the removed argument", async () => {
  expect(decodeParticipation(loop.owner_removed)).toEqual(loop.owner_removed);
  await visitComposer(({ path }) =>
    path === PARTICIPATION ? json(loop.owner_removed) : undefined,
  );
  expect(
    await screen.findByText("Your Opinion was removed. Delete it to post again."),
  ).toBeTruthy();
  expect(screen.getByRole("button", { name: "Delete Opinion" })).toBeEnabled();
  expect(screen.queryByText(loop.owner_removed.opinion.body)).toBeNull();
});
