import { fireEvent, screen, waitFor } from "expo-router/testing-library";

import { queryKeys } from "@/server-state/query";
import { opinionCoreFixtures as f } from "@/test-utils/opinionFixtures";
import { opinionEngineFixtures as engine } from "@/test-utils/opinionEngineFixtures";
import {
  LIST,
  OPINION,
  OPINIONS,
  PARTICIPATION,
  visitComposer,
} from "@/test-utils/opinionComposer";
import { json } from "@/test-utils/readingApp";

jest.mock("expo-crypto", () => ({
  randomUUID: () => jest.requireActual("node:crypto").randomUUID(),
}));

// The reader's account ID is 1; the composer writes Story 45.
const STORY_PULSE = queryKeys.pulse("1", "45");
const OTHER_PULSE = queryKeys.pulse("1", "46");

function seedPulses(runtime: Awaited<ReturnType<typeof visitComposer>>["runtime"]) {
  runtime.queryClient.setQueryData(STORY_PULSE, engine.pulse);
  runtime.queryClient.setQueryData(OTHER_PULSE, { ...engine.pulse, story_id: "46" });
}

function expectOnlyStoryPulseInvalidated(
  runtime: Awaited<ReturnType<typeof visitComposer>>["runtime"],
) {
  expect(runtime.queryClient.getQueryState(STORY_PULSE)?.isInvalidated).toBe(true);
  expect(runtime.queryClient.getQueryState(OTHER_PULSE)?.isInvalidated).toBe(false);
}

it("invalidates the Story's Pulse after publishing an Opinion", async () => {
  const { app, runtime } = await visitComposer(({ path, method, body }) =>
    path === OPINIONS && method === "POST"
      ? json(
          { ...f.opinion, ...(body as object), viewer: f.participationPublished.opinion.viewer },
          201,
        )
      : undefined,
  );
  seedPulses(runtime);
  await fireEvent.press(await screen.findByRole("radio", { name: "Support" }));
  await fireEvent.changeText(screen.getByLabelText("Your argument"), "My argument.");
  await fireEvent.press(screen.getByRole("button", { name: "Publish Opinion" }));
  await waitFor(() => expect(app.pathname()).toBe(LIST));

  expectOnlyStoryPulseInvalidated(runtime);
});

it("invalidates the Story's Pulse after editing an Opinion", async () => {
  const old = f.participationPublished.opinion;
  const edited = { ...old, body: "A new reason.", revision: old.revision + 1 };
  let saved = false;
  const { app, runtime } = await visitComposer(({ path, method }) => {
    if (path === OPINION && method === "PATCH") {
      saved = true;
      return json(edited);
    }
    if (path === PARTICIPATION)
      return json(
        saved ? { ...f.participationPublished, opinion: edited } : f.participationPublished,
      );
  });
  expect(await screen.findByDisplayValue(old.body)).toBeTruthy();
  seedPulses(runtime);
  await fireEvent.changeText(screen.getByLabelText("Your argument"), "A new reason.");
  await fireEvent.press(screen.getByRole("button", { name: "Save Opinion" }));
  await waitFor(() => expect(app.pathname()).toBe(LIST));

  expectOnlyStoryPulseInvalidated(runtime);
});

it("invalidates the Story's Pulse after deleting an Opinion", async () => {
  let deleted = false;
  const { app, runtime } = await visitComposer(({ path, method }) => {
    if (path === OPINION && method === "DELETE") {
      deleted = true;
      return new Response(null, { status: 204 });
    }
    if (path === PARTICIPATION)
      return json(deleted ? f.participationNone : f.participationPublished);
  });
  await screen.findByRole("button", { name: "Delete Opinion" });
  seedPulses(runtime);
  await fireEvent.press(screen.getByRole("button", { name: "Delete Opinion" }));
  await fireEvent.press(screen.getByRole("button", { name: "Confirm deletion" }));
  await waitFor(() => expect(app.pathname()).toBe(LIST));

  expectOnlyStoryPulseInvalidated(runtime);
});
