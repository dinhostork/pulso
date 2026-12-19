import { router } from "expo-router";
import { act, fireEvent, screen, waitFor } from "expo-router/testing-library";
import { AccessibilityInfo } from "react-native";

import { opinionCoreFixtures as f } from "@/test-utils/opinionFixtures";
import {
  COMPOSE,
  DISPLAY_NAME,
  error,
  LIST,
  OPINION,
  OPINIONS,
  PARTICIPATION,
  PROFILE,
  visitComposer,
} from "@/test-utils/opinionComposer";
import { json } from "@/test-utils/readingApp";

jest.mock("expo-crypto", () => ({
  randomUUID: () => jest.requireActual("node:crypto").randomUUID(),
}));

async function draft(body = "My argument.") {
  await fireEvent.press(await screen.findByRole("radio", { name: "Support" }));
  await fireEvent.changeText(screen.getByLabelText("Your argument"), body);
}

async function publish() {
  await fireEvent.press(screen.getByRole("button", { name: "Publish Opinion" }));
}

it("publishes a normalized argument with one position and returns to the list", async () => {
  const { app, runtime } = await visitComposer(({ path, method, body }) =>
    path === OPINIONS && method === "POST"
      ? json(
          { ...f.opinion, ...(body as object), viewer: f.participationPublished.opinion.viewer },
          201,
        )
      : undefined,
  );
  await draft("  Cafe\u0301\r\n👩‍💻 ");
  expect(screen.getByTestId("opinion-position-group")).toHaveProp(
    "accessibilityRole",
    "radiogroup",
  );
  expect(screen.getByRole("radio", { name: "Support" })).toBeChecked();
  expect(screen.getByLabelText("8 of 500 characters")).toBeTruthy();
  await publish();
  await waitFor(() => expect(app.pathname()).toBe(LIST));
  expect(runtime.productCalls.find((r) => r.method === "POST")?.body).toEqual({
    client_request_id: expect.stringMatching(/^[a-f0-9-]{36}$/),
    position: "SUPPORT",
    body: "Café\n👩‍💻",
  });
});

it("says the argument may be grouped into a Perspective", async () => {
  await visitComposer();
  expect(
    await screen.findByText(
      "Your argument may be grouped with similar opinions to help represent the main Perspectives in the community.",
    ),
  ).toBeTruthy();
});

it("announces counter thresholds and prevents an argument over the server limit", async () => {
  const announce = jest
    .spyOn(AccessibilityInfo, "announceForAccessibility")
    .mockImplementation(() => {});
  try {
    await visitComposer();
    await draft("😃".repeat(450));
    expect(screen.getByLabelText("450 of 500 characters")).toBeTruthy();
    await fireEvent.changeText(screen.getByLabelText("Your argument"), "😃".repeat(501));
    expect(announce.mock.calls).toEqual([
      ["450 characters. 50 remaining."],
      ["500 character limit reached."],
    ]);
    expect(
      screen.getByRole("alert", { name: "Keep your argument to 500 characters." }),
    ).toBeTruthy();
    expect(screen.getByRole("button", { name: "Publish Opinion" })).toBeDisabled();
  } finally {
    announce.mockRestore();
  }
});

it("reloads an existing Opinion after a publish conflict", async () => {
  let conflict = false;
  await visitComposer(({ path, method }) => {
    if (path === OPINIONS && method === "POST") {
      conflict = true;
      return error(409, "opinion_exists");
    }
    if (path === PARTICIPATION && conflict) return json(f.participationPublished);
    return undefined;
  });
  await draft();
  await publish();
  expect(await screen.findByDisplayValue(f.participationPublished.opinion.body)).toBeTruthy();
  expect(screen.getByRole("button", { name: "Save Opinion" })).toBeEnabled();
});

it("preserves the draft and request ID on the server-required display-name round trip", async () => {
  let published = 0;
  const { app, runtime } = await visitComposer(({ path, method, body }) => {
    if (path === PROFILE && method === "PATCH")
      return json({ id: "1", username: "reader", display_name: "Pensador" });
    if (path === OPINIONS && method === "POST") {
      published++;
      return published === 1
        ? error(409, "display_name_required")
        : json({ ...f.opinion, ...(body as object) });
    }
    return undefined;
  });
  await draft();
  await publish();
  await waitFor(() => expect(app.pathname()).toBe(DISPLAY_NAME));
  await fireEvent.changeText(await screen.findByLabelText("Display name"), "Pensador");
  await fireEvent.press(screen.getByRole("button", { name: "Save display name" }));
  await waitFor(() => expect(app.pathname()).toBe(COMPOSE));
  expect(screen.getByDisplayValue("My argument.")).toBeTruthy();
  expect(screen.getByRole("radio", { name: "Support" })).toBeChecked();
  await publish();
  await waitFor(() => expect(app.pathname()).toBe(LIST));
  const writes = runtime.productCalls.filter((r) => r.method === "POST");
  expect(writes).toHaveLength(2);
  expect(writes[1].body).toEqual(writes[0].body);
});

it("prefills an edit, sends its revision, and requires reload after a conflict", async () => {
  const old = f.participationPublished.opinion;
  let changed = false;
  const { runtime } = await visitComposer(({ path, method }) => {
    if (path === OPINION && method === "PATCH") {
      changed = true;
      return error(409, "revision_conflict");
    }
    if (path === PARTICIPATION)
      return json(
        changed
          ? {
              ...f.participationPublished,
              opinion: { ...old, body: "Current wording", revision: old.revision + 1 },
            }
          : f.participationPublished,
      );
  });
  expect(await screen.findByDisplayValue(old.body)).toBeTruthy();
  await draft("My attempted edit");
  await fireEvent.press(screen.getByRole("button", { name: "Save Opinion" }));
  expect(await screen.findByText(/Your Opinion changed on another device/)).toBeTruthy();
  expect(screen.getByRole("button", { name: "Save Opinion" })).toBeDisabled();
  expect(runtime.productCalls.find((r) => r.method === "PATCH")?.body).toEqual({
    expected_revision: old.revision,
    position: "SUPPORT",
    body: "My attempted edit",
  });
  await fireEvent.press(screen.getByRole("button", { name: "Reload Opinion" }));
  expect(await screen.findByDisplayValue("Current wording")).toBeTruthy();
});

it("requires confirmation before deleting and withdraws the position", async () => {
  let deleted = false;
  const { app, runtime } = await visitComposer(({ path, method }) => {
    if (path === OPINION && method === "DELETE") {
      deleted = true;
      return new Response(null, { status: 204 });
    }
    if (path === PARTICIPATION)
      return json(deleted ? f.participationNone : f.participationPublished);
  });
  await fireEvent.press(await screen.findByRole("button", { name: "Delete Opinion" }));
  expect(screen.getByText(/Your position on this Story will be withdrawn/)).toBeTruthy();
  expect(deleted).toBe(false);
  await fireEvent.press(screen.getByRole("button", { name: "Cancel deletion" }));
  expect(deleted).toBe(false);
  await fireEvent.press(screen.getByRole("button", { name: "Delete Opinion" }));
  await fireEvent.press(screen.getByRole("button", { name: "Confirm deletion" }));
  await waitFor(() => expect(app.pathname()).toBe(LIST));
  expect(runtime.productCalls.filter((r) => r.method === "DELETE")).toHaveLength(1);
});

it.each([
  [410, "story_unavailable", "This Story is no longer available."],
  [429, "rate_limited", "Too many requests. Wait before trying again."],
] as const)(
  "shows a next action after %s without replaying automatically",
  async (status, code, message) => {
    const { runtime } = await visitComposer(({ path, method }) =>
      path === OPINIONS && method === "POST" ? error(status, code) : undefined,
    );
    await draft();
    await publish();
    expect(await screen.findByText(message)).toBeTruthy();
    expect(runtime.productCalls.filter((r) => r.method === "POST")).toHaveLength(1);
  },
);

it("asks before discarding an unsaved argument on back", async () => {
  const { app } = await visitComposer();
  await draft();
  await act(() => router.back());
  expect(await screen.findByText("Leave and discard your unsaved changes?")).toBeTruthy();
  await fireEvent.press(screen.getByRole("button", { name: "Keep editing" }));
  expect(screen.getByDisplayValue("My argument.")).toBeTruthy();
  await act(() => router.back());
  await fireEvent.press(await screen.findByRole("button", { name: "Discard changes" }));
  await waitFor(() => expect(app.pathname()).toBe("/"));
});

it("shows removed state after the server closes an Opinion mid-edit", async () => {
  let removed = false;
  await visitComposer(({ path, method }) => {
    if (path === OPINION && method === "PATCH") {
      removed = true;
      return error(409, "opinion_not_open");
    }
    if (path === PARTICIPATION)
      return json(removed ? f.participationRemoved : f.participationPublished);
  });
  await draft();
  await fireEvent.press(screen.getByRole("button", { name: "Save Opinion" }));
  expect(
    await screen.findByText("Your Opinion was removed. Delete it to post again."),
  ).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Save Opinion" })).toBeNull();
  expect(screen.getByRole("button", { name: "Delete Opinion" })).toBeEnabled();
});

it("reconciles an ambiguous deletion without sending it again", async () => {
  let deleted = false;
  const { app, runtime } = await visitComposer(({ path, method }) => {
    if (path === OPINION && method === "DELETE") {
      deleted = true;
      return error(502, "server_error");
    }
    if (path === PARTICIPATION)
      return json(deleted ? f.participationNone : f.participationPublished);
  });
  await fireEvent.press(await screen.findByRole("button", { name: "Delete Opinion" }));
  await fireEvent.press(screen.getByRole("button", { name: "Confirm deletion" }));
  await waitFor(() => expect(app.pathname()).toBe(LIST));
  expect(runtime.productCalls.filter((request) => request.method === "DELETE")).toHaveLength(1);
});

it("surfaces the first missing field on an invalid keyboard submission", async () => {
  await visitComposer();
  const input = await screen.findByLabelText("Your argument");
  await fireEvent(input, "submitEditing");
  expect(screen.getByText("Choose a position.")).toBeTruthy();
  await fireEvent.press(screen.getByRole("radio", { name: "Support" }));
  await fireEvent(input, "submitEditing");
  expect(screen.getByText("Write an argument.")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Publish Opinion" })).toBeDisabled();
});
