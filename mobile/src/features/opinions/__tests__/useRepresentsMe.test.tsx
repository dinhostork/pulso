import { act, fireEvent, screen, waitFor } from "expo-router/testing-library";

import { queryKeys } from "@/server-state/query";
import { opinionCoreFixtures as f } from "@/test-utils/opinionFixtures";
import { error, HEADER, visitThread } from "@/test-utils/opinionThread";
import { json } from "@/test-utils/readingApp";
import { deferred } from "@/test-utils/stories";

const markPath = `${HEADER}/represents-me`;
const opinion = (selected = false, outdated = false) => ({
  ...f.opinion,
  represents_count: selected ? 9 : 8,
  viewer: {
    ...f.opinion.viewer,
    is_author: false,
    represents_me: selected,
    represents_me_outdated: outdated,
  },
});
const confirmation = (selected: boolean) =>
  json({ opinion_id: "29", represents_me: selected, represents_count: selected ? 9 : 8 });

it("shares confirmed mark and unmark across list and header caches", async () => {
  const late = deferred<Response>();
  const { runtime } = await visitThread(({ path, method }) =>
    path === HEADER
      ? json(opinion())
      : path === markPath
        ? method === "PUT"
          ? late.promise
          : confirmation(false)
        : undefined,
  );
  runtime.queryClient.setQueryData(queryKeys.opinions("1", "45", null), {
    pages: [{ ...f.opinionPage, results: [opinion()] }],
    pageParams: [null],
  });
  const button = await screen.findByRole("button", { name: "Represents me" });
  await fireEvent.press(button);
  await waitFor(() => expect(button).toBeBusy());
  expect(button).not.toBeSelected();
  await fireEvent.press(button);
  expect(runtime.productCalls.filter((r) => r.path === markPath)).toHaveLength(1);
  await act(() => late.resolve(confirmation(true)));
  await waitFor(() => expect(button).toBeSelected());
  expect(runtime.queryClient.getQueryData(queryKeys.opinions("1", "45", null))).toMatchObject({
    pages: [{ results: [{ represents_count: 9, viewer: { represents_me: true } }] }],
  });
  await fireEvent.press(button);
  await waitFor(() => expect(button).not.toBeSelected());
  expect(runtime.productCalls.filter((r) => r.path === markPath).map((r) => r.method)).toEqual([
    "PUT",
    "DELETE",
  ]);
});

it("re-reads after a lost response and accepts confirmed state without another write", async () => {
  let submitted = false;
  const { runtime } = await visitThread(({ path }) => {
    if (path === HEADER) return json(opinion(submitted));
    if (path === markPath) {
      submitted = true;
      return error(502, "server_error");
    }
  });
  const button = await screen.findByRole("button", { name: "Represents me" });
  await fireEvent.press(button);
  await waitFor(() => expect(button).toBeSelected());
  expect(runtime.productCalls.filter((r) => r.path === markPath)).toHaveLength(1);
});

it("keeps an outdated mark without a request, or replaces it using sequential DELETE and PUT", async () => {
  const { runtime } = await visitThread(({ path, method }) =>
    path === HEADER
      ? json(opinion(true, true))
      : path === markPath
        ? confirmation(method === "PUT")
        : undefined,
  );
  const keep = await screen.findByRole("button", { name: "Keep" });
  await fireEvent.press(keep);
  expect(screen.queryByText("Edited after you marked it")).toBeNull();
  expect(runtime.productCalls.filter((r) => r.path === markPath)).toHaveLength(0);
  // A fresh visit with an outdated mark offers the action again; first reset
  // the screen's local Keep decision by changing the server revision.
  await act(() =>
    runtime.queryClient.setQueryData(queryKeys.opinion("1", "29"), {
      ...opinion(true, true),
      revision: 99,
    }),
  );
  await fireEvent.press(await screen.findByRole("button", { name: "Mark again" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "Represents me" })).toBeSelected());
  await waitFor(() =>
    expect(runtime.productCalls.filter((r) => r.path === markPath).map((r) => r.method)).toEqual([
      "DELETE",
      "PUT",
    ]),
  );
  await waitFor(() => expect(screen.queryByText("Edited after you marked it")).toBeNull());
});

it("keeps the prior value on 429 and only retries when asked", async () => {
  const { runtime } = await visitThread(({ path }) =>
    path === HEADER ? json(opinion()) : path === markPath ? error(429, "rate_limited") : undefined,
  );
  const button = await screen.findByRole("button", { name: "Represents me" });
  await fireEvent.press(button);
  expect(await screen.findByText("Too many requests. Wait before trying again.")).toBeTruthy();
  expect(button).not.toBeSelected();
  expect(runtime.productCalls.filter((r) => r.path === markPath)).toHaveLength(1);
  await fireEvent.press(screen.getByRole("button", { name: "Try again" }));
  expect(runtime.productCalls.filter((r) => r.path === markPath).map((r) => r.method)).toEqual([
    "PUT",
    "PUT",
  ]);
});
