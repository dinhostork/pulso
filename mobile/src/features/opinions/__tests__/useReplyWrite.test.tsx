import { router } from "expo-router";
import { act, fireEvent, screen, waitFor } from "expo-router/testing-library";

import { opinionHref } from "@/navigation/routes";
import { queryKeys } from "@/server-state/query";
import { opinionCoreFixtures as f } from "@/test-utils/opinionFixtures";
import {
  error,
  HEADER,
  ownReply,
  REPLIES,
  REPLY,
  response,
  THREAD,
  visitThread,
} from "@/test-utils/opinionThread";
import { json } from "@/test-utils/readingApp";
import { deferred } from "@/test-utils/stories";

jest.mock("expo-crypto", () => ({
  randomUUID: () => jest.requireActual("node:crypto").randomUUID(),
}));

async function send(body = "My new reply.") {
  await fireEvent.changeText(await screen.findByLabelText("Write a reply"), body);
  await fireEvent.press(screen.getByRole("button", { name: "Send reply" }));
}

it.each([200, 201])(
  "appends a confirmed %s reply once and adopts the parent count",
  async (status) => {
    let count = 0;
    const row = { ...ownReply, body: "My new reply." };
    const { runtime } = await visitThread(({ path, method }) => {
      if (path === HEADER) return json({ ...f.opinion, reply_count: count });
      if (path === REPLIES && method === "POST") {
        count = 1;
        return json(row, status);
      }
    });
    runtime.queryClient.setQueryData(queryKeys.opinions("1", "45", null), {
      pages: [{ ...f.opinionPage, results: [{ ...f.opinion, reply_count: 0 }] }],
      pageParams: [null],
    });
    await send();
    expect(await screen.findByText(row.body)).toBeTruthy();
    await waitFor(() =>
      expect(runtime.queryClient.getQueryData(queryKeys.opinions("1", "45", null))).toMatchObject({
        pages: [{ results: [{ reply_count: 1 }] }],
      }),
    );
    expect(runtime.productCalls.filter((r) => r.method === "POST")).toHaveLength(1);
  },
);

it("uses the fresh cursor chain to reconcile a private UUID and body after a lost response", async () => {
  let key: string | null = null;
  const { runtime } = await visitThread(({ path, method, body, query }) => {
    if (path !== REPLIES) return;
    if (method === "POST") {
      key = (body as { client_request_id: string }).client_request_id;
      return error(502, "server_error");
    }
    if (key && query.has("cursor"))
      return response([
        {
          ...ownReply,
          id: "38",
          body: "My new reply.",
          viewer: { ...ownReply.viewer, client_request_id: key },
        },
      ]);
    return key ? response([ownReply], "new-tail") : response([ownReply]);
  });
  await send();
  expect(await screen.findByTestId("reply-38")).toBeTruthy();
  expect(screen.queryByText("Not sent.")).toBeNull();
  expect(runtime.productCalls.filter((r) => r.method === "POST")).toHaveLength(1);
  expect(runtime.productCalls.some((r) => r.query.get("cursor") === "new-tail")).toBe(true);
});

it("does not mistake an identical earlier reply for success and retries with the same request", async () => {
  const earlier = {
    ...ownReply,
    body: "My new reply.",
    viewer: { ...ownReply.viewer, client_request_id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa" },
  };
  let calls = 0;
  const { runtime } = await visitThread(({ path, method }) => {
    if (path !== REPLIES) return;
    if (method === "GET") return response([earlier]);
    if (++calls === 1) return error(502, "server_error");
    return json({ ...earlier, id: "38" }, 200);
  });
  await send();
  expect(await screen.findByText("Not sent.")).toBeTruthy();
  expect(screen.getByLabelText("Write a reply")).toHaveProp("editable", false);
  expect(calls).toBe(1);
  await fireEvent.press(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByTestId("reply-38")).toBeTruthy();
  const writes = runtime.productCalls.filter((r) => r.method === "POST");
  expect(writes).toHaveLength(2);
  expect(writes[1].body).toEqual(writes[0].body);
});

it("does not append beyond an incomplete cursor chain and still offers a fresh load at its end", async () => {
  let sent = false;
  const newRow = { ...ownReply, id: "39", body: "My new reply." };
  const { runtime } = await visitThread(({ path, method, query }) => {
    if (path !== REPLIES) return;
    if (method === "POST") {
      sent = true;
      return json(newRow, 201);
    }
    if (query.has("cursor")) return response([{ ...ownReply, id: "38" }]);
    return sent
      ? response([ownReply, { ...ownReply, id: "38" }, newRow])
      : response([ownReply], "old-tail");
  });
  await send();
  await waitFor(() => expect(screen.getByLabelText("Write a reply")).toHaveDisplayValue(""));
  expect(screen.queryByTestId("reply-39")).toBeNull();
  await fireEvent.press(screen.getByRole("button", { name: "Load newer replies" }));
  expect(await screen.findByTestId("reply-38")).toBeTruthy();
  expect(screen.queryByTestId("reply-39")).toBeNull();
  await fireEvent.press(screen.getByRole("button", { name: "Load newer replies" }));
  expect(await screen.findByTestId("reply-39")).toBeTruthy();
  expect(runtime.productCalls.filter((r) => r.method === "POST")).toHaveLength(1);
});

it("removes a confirmed deletion, refreshes the count, and requires confirmation", async () => {
  let deleted = false;
  const { runtime } = await visitThread(({ path, method }) => {
    if (path === HEADER) return json({ ...f.opinion, reply_count: deleted ? 0 : 1 });
    if (path === REPLIES) return response(deleted ? [] : [ownReply]);
    if (path === REPLY && method === "DELETE") {
      deleted = true;
      return new Response(null, { status: 204 });
    }
  });
  await fireEvent.press(await screen.findByRole("button", { name: "Reply options" }));
  await fireEvent.press(screen.getByRole("button", { name: "Delete reply" }));
  expect(deleted).toBe(false);
  await fireEvent.press(screen.getByRole("button", { name: "Confirm reply deletion" }));
  await waitFor(() => expect(screen.queryByTestId("reply-37")).toBeNull());
  await waitFor(() =>
    expect(runtime.queryClient.getQueryData(queryKeys.opinion("1", "29"))).toMatchObject({
      reply_count: 0,
    }),
  );
});

it("drops a pending draft and ignores its late response across session boundaries", async () => {
  const late = deferred<Response>();
  const { runtime, app } = await visitThread(({ path, method, user }) => {
    if (path !== REPLIES) return;
    if (method === "POST") return late.promise;
    return response(user === "reader" ? [ownReply] : []);
  });
  await send();
  await waitFor(() => expect(screen.getByRole("button", { name: "Send reply" })).toBeBusy());
  expect(screen.getByLabelText("Write a reply")).toHaveProp("editable", false);
  await act(async () => {
    await runtime.controller.signIn("other", "secret-b");
  });
  if (app.pathname() !== THREAD) await act(() => router.push(opinionHref("29")));
  expect(await screen.findByLabelText("Write a reply")).toHaveDisplayValue("");
  await act(() => late.resolve(json({ ...ownReply, id: "38", body: "My new reply." }, 201)));
  expect(runtime.queryClient.getQueryData(queryKeys.opinion("1", "29"))).toBeUndefined();
  expect(runtime.queryClient.getQueryData(queryKeys.replies("1", "29"))).toBeUndefined();
  expect(screen.queryByTestId("reply-38")).toBeNull();
});
