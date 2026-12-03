import { router } from "expo-router";
import { act, fireEvent, screen, waitFor, within } from "expo-router/testing-library";
import { AccessibilityInfo } from "react-native";

import type { Opinion, Reply } from "@/api/types";
import { opinionCoreFixtures as f } from "@/test-utils/opinionFixtures";
import {
  HEADER,
  REPLIES,
  REPLY,
  error,
  ownReply,
  publicReply,
  response,
  visitThread,
} from "@/test-utils/opinionThread";
import { json } from "@/test-utils/readingApp";
import { deferred } from "@/test-utils/stories";

jest.mock("expo-crypto", () => ({
  randomUUID: () => jest.requireActual("node:crypto").randomUUID(),
}));

const removed = f.opinionPage.results.find((item) => item.state === "DELETED")!;
function tombstone(state: "REMOVED" | "DELETED"): Opinion {
  return {
    ...removed,
    state,
    author: null,
    body: null,
    position: null,
    revision: null,
    represents_count: null,
    id: "29",
  };
}

it("opens a cold link with Feed beneath and renders flat, accessible reply cards", async () => {
  const edited: Reply = {
    ...ownReply,
    id: "38",
    body: "My revised wording.",
    edited_at: "2026-09-25T13:00:01Z",
  };
  const { app } = await visitThread(({ path }) =>
    path === REPLIES ? response([publicReply, edited]) : undefined,
  );
  expect(await screen.findByText(f.opinion.body)).toBeTruthy();
  const first = within(await screen.findByTestId("reply-37"));
  expect(first.getByLabelText(/Caio Vale, .*Here is one way to fund it/)).toBeTruthy();
  expect(first.queryByRole("button", { name: "Edit reply" })).toBeNull();
  expect(first.queryByText(/supports|represents/i)).toBeNull();
  const second = within(screen.getByTestId("reply-38"));
  expect(second.getByLabelText(/edited: My revised wording/)).toBeTruthy();
  await fireEvent.press(second.getByRole("button", { name: "Reply options" }));
  expect(second.getByRole("button", { name: "Edit reply" })).toBeEnabled();
  expect(second.getByRole("button", { name: "Delete reply" })).toBeEnabled();
  await act(() => router.back());
  await waitFor(() => expect(app.pathname()).toBe("/"));
});

it.each([
  ["DELETED", "This Opinion was deleted."],
  ["REMOVED", "This Opinion was removed for breaking the community rules."],
] as const)(
  "shows a %s tombstone, keeps replies, and closes the new composer",
  async (state, message) => {
    await visitThread(({ path }) =>
      path === HEADER
        ? json(tombstone(state))
        : path === REPLIES
          ? response([ownReply])
          : undefined,
    );
    expect(await screen.findByText(message)).toBeTruthy();
    expect(await screen.findByText("Replies are closed.")).toBeTruthy();
    expect(screen.queryByLabelText("Write a reply")).toBeNull();
    await fireEvent.press(screen.getByRole("button", { name: "Reply options" }));
    await fireEvent.press(screen.getByRole("button", { name: "Edit reply" }));
    expect(await screen.findByLabelText("Edit your reply")).toHaveDisplayValue(ownReply.body);
  },
);

it("closes the composer and refreshes the tombstone when the parent is deleted mid-send", async () => {
  let deleted = false;
  await visitThread(({ path, method }) => {
    if (path === HEADER) return json(deleted ? tombstone("DELETED") : f.opinion);
    if (path === REPLIES && method === "GET") return response([ownReply]);
    if (path === REPLIES && method === "POST") {
      deleted = true;
      return error(409, "opinion_not_open");
    }
  });
  await fireEvent.changeText(await screen.findByLabelText("Write a reply"), "Cannot post this.");
  await fireEvent.press(screen.getByRole("button", { name: "Send reply" }));
  expect(await screen.findByText("This Opinion was deleted.")).toBeTruthy();
  expect(await screen.findByText("This Opinion no longer accepts new replies.")).toBeTruthy();
  expect(screen.queryByLabelText("Write a reply")).toBeNull();
  expect(screen.getByText(ownReply.body)).toBeTruthy();
});

it("loads, reports a list failure, and reloads to an empty state", async () => {
  const first = deferred<Response>();
  let attempt = 0;
  await visitThread(({ path }) =>
    path === REPLIES ? (++attempt === 1 ? first.promise : response()) : undefined,
  );
  expect(await screen.findByText("Loading replies")).toBeTruthy();
  await act(() => first.resolve(error(500, "server_error")));
  expect(await screen.findByText("Could not load replies.")).toBeTruthy();
  await fireEvent.press(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText("No replies yet")).toBeTruthy();
});

it.each([
  [404, "opinion_not_found", "Opinion not found"],
  [410, "story_unavailable", "This Story is no longer available."],
] as const)("handles %s without exposing a composer", async (status, code, message) => {
  const { app } = await visitThread(({ path }) =>
    path === HEADER || path === REPLIES ? error(status, code) : undefined,
  );
  expect(await screen.findByText(message)).toBeTruthy();
  expect(screen.queryByLabelText("Write a reply")).toBeNull();
  await fireEvent.press(screen.getByRole("button", { name: "Go back" }));
  await waitFor(() => expect(app.pathname()).toBe("/"));
});

it("stops at 10 oldest-first pages and can reset the cursor chain", async () => {
  const { runtime } = await visitThread(({ path, query }) => {
    if (path !== REPLIES) return;
    const index = Number(query.get("cursor") ?? "1");
    return response(
      [{ ...publicReply, id: String(37 + index), body: `Order ${index}` }],
      String(index + 1),
    );
  });
  for (let page = 2; page <= 10; page++) {
    await fireEvent.press(await screen.findByRole("button", { name: "Load newer replies" }));
    expect(await screen.findByText(`Order ${page}`)).toBeTruthy();
  }
  expect(screen.queryByRole("button", { name: "Load newer replies" })).toBeNull();
  expect(runtime.productCalls.filter((r) => r.path === REPLIES)).toHaveLength(10);
  await fireEvent.press(screen.getByRole("button", { name: "Refresh replies" }));
  await waitFor(() => expect(screen.queryByText("Order 10")).toBeNull());
});

it("requires the current revision on edit and reloads after a conflict", async () => {
  let conflict = false;
  const { runtime } = await visitThread(({ path, method }) => {
    if (path === REPLIES)
      return response([
        conflict ? { ...ownReply, body: "From another device", revision: 2 } : ownReply,
      ]);
    if (path === REPLY && method === "PATCH") {
      conflict = true;
      return error(409, "revision_conflict");
    }
  });
  await fireEvent.press(await screen.findByRole("button", { name: "Reply options" }));
  await fireEvent.press(screen.getByRole("button", { name: "Edit reply" }));
  await fireEvent.changeText(screen.getByLabelText("Edit your reply"), "Not the latest");
  await fireEvent.press(screen.getByRole("button", { name: "Save reply" }));
  expect(await screen.findByText(/Your reply changed on another device/)).toBeTruthy();
  expect(runtime.productCalls.find((r) => r.method === "PATCH")?.body).toEqual({
    expected_revision: 1,
    body: "Not the latest",
  });
  await fireEvent.press(screen.getByRole("button", { name: "Reload replies" }));
  expect(await screen.findByText("From another device")).toBeTruthy();
  expect(screen.queryByLabelText("Edit your reply")).toBeNull();
});

it("withdraws a cached own reply after archival without displaying the old text", async () => {
  let archived = false;
  const { runtime } = await visitThread(({ path, method }) => {
    if (path === REPLY && method === "DELETE") return new Response(null, { status: 204 });
    if (path === REPLIES) return archived ? error(410, "story_unavailable") : response([ownReply]);
    if (path === HEADER && archived) return error(410, "story_unavailable");
  });
  expect(await screen.findByText(ownReply.body)).toBeTruthy();
  archived = true;
  await fireEvent(screen.getByTestId("opinion-thread-replies"), "refresh");
  expect(await screen.findByText("This Story is no longer available.")).toBeTruthy();
  expect(screen.queryByText(ownReply.body)).toBeNull();
  expect(screen.queryByLabelText("Write a reply")).toBeNull();
  await fireEvent.press(screen.getByRole("button", { name: "Reply options" }));
  await fireEvent.press(screen.getByRole("button", { name: "Delete reply" }));
  expect(screen.getByText(/Delete your reply\?/)).toBeTruthy();
  expect(runtime.productCalls.filter((r) => r.method === "DELETE")).toHaveLength(0);
  await fireEvent.press(screen.getByRole("button", { name: "Confirm reply deletion" }));
  await waitFor(() => expect(screen.queryByTestId("reply-37")).toBeNull());
  expect(runtime.productCalls.filter((r) => r.method === "DELETE")).toHaveLength(1);
});

it("counts Unicode points, announces thresholds and disables invalid text", async () => {
  const announce = jest
    .spyOn(AccessibilityInfo, "announceForAccessibility")
    .mockImplementation(() => {});
  try {
    await visitThread();
    const field = await screen.findByLabelText("Write a reply");
    await fireEvent.changeText(field, "😃".repeat(450));
    expect(screen.getByLabelText("450 of 500 characters")).toBeTruthy();
    await fireEvent.changeText(field, "😃".repeat(501));
    expect(announce.mock.calls).toEqual([
      ["450 characters. 50 remaining."],
      ["500 character limit reached."],
    ]);
    expect(screen.getByRole("button", { name: "Send reply" })).toBeDisabled();
  } finally {
    announce.mockRestore();
  }
});
