import { router } from "expo-router";
import { act, fireEvent, screen, waitFor } from "expo-router/testing-library";

import { storyHref, storyOpinionsHref } from "@/navigation/routes";
import { queryKeys } from "@/server-state/query";
import { opinionCoreFixtures as f } from "@/test-utils/opinionFixtures";
import {
  json,
  readingProduct,
  renderReadingApp,
  storedSession,
  type ProductHandler,
} from "@/test-utils/readingApp";
import { deferred } from "@/test-utils/stories";

const THREAD = "/stories/45/opinions";
const API_THREAD = `/api${THREAD}`;
const sample = f.opinion;
const missing = (status: number, code: string) => json({ code, detail: "Test response." }, status);
const page = (results: unknown[], next: string | null = null) =>
  json({ ordering: "opinion_created_desc_v1", results, next_cursor: next });

type Handler = (request: Parameters<ProductHandler>[0]) => Response | Promise<Response> | undefined;
async function visit(handler?: Handler, initialUrl = THREAD) {
  const runtime = await storedSession("reader", (request) => {
    const response = handler?.(request);
    if (response) return response;
    if (request.path.endsWith("/participation")) return json(f.participationNone);
    if (request.path.endsWith("/opinions")) return page([sample]);
    return readingProduct(request);
  });
  const app = await renderReadingApp(runtime, initialUrl);
  await waitFor(() => expect(runtime.controller.snapshot().status).toBe("authenticated"));
  return { runtime, app };
}

it("keeps discussion off the Story: its entrance opens the Pulse, which leads to the list", async () => {
  const { runtime, app } = await visit(undefined, "/");
  await screen.findByRole("header", { name: "Feed" });
  await act(() => router.push(storyHref("45")));
  const sources = await screen.findByRole("button", { name: "View current sources" });
  expect(sources).toBeTruthy();
  expect(
    runtime.productCalls.some((r) => /\/opinions$|\/participation$|\/pulse$/.test(r.path)),
  ).toBe(false);
  await fireEvent.press(await screen.findByRole("button", { name: "Opinions from Pulso users" }));
  await waitFor(() => expect(app.pathname()).toBe("/stories/45/pulse"));
  await act(() => router.push(storyOpinionsHref("45")));
  expect(await screen.findByText(sample.body)).toBeTruthy();
  expect(app.pathname()).toBe(THREAD);
  await act(() => router.back());
  await waitFor(() => expect(app.pathname()).toBe("/stories/45/pulse"));
  await act(() => router.back());
  await waitFor(() => expect(app.pathname()).toBe("/stories/45"));
});

it("opens on the position filter that the route names", async () => {
  const { runtime } = await visit(undefined, `${THREAD}?position=PARTIAL`);
  expect(await screen.findByRole("tab", { name: "Partly support" })).toBeSelected();
  await waitFor(() =>
    expect(
      runtime.productCalls.some(
        (r) => r.path === API_THREAD && r.query.get("position") === "PARTIAL",
      ),
    ).toBe(true),
  );
  expect(runtime.productCalls.some((r) => r.path === API_THREAD && !r.query.has("position"))).toBe(
    false,
  );
});

it("ignores an unknown position filter in the route", async () => {
  await visit(undefined, `${THREAD}?position=MAYBE`);
  expect(await screen.findByRole("tab", { name: "All" })).toBeSelected();
});

it("opens the cold deep link with Feed underneath and does not add a tab", async () => {
  const { app } = await visit();
  await screen.findByText(sample.body);
  expect(router.canGoBack()).toBe(true);
  await act(() => router.back());
  await waitFor(() => expect(app.pathname()).toBe("/"));
  expect(await screen.findByRole("header", { name: "Feed" })).toBeTruthy();
});

it("shows loading, retry, then empty with the composer action", async () => {
  const first = deferred<Response>();
  let attempt = 0;
  await visit(({ path }) =>
    path.endsWith("/opinions") ? (++attempt === 1 ? first.promise : page([])) : undefined,
  );
  expect(await screen.findByText("Loading Opinions")).toBeTruthy();
  await act(() => first.resolve(missing(500, "server_error")));
  expect(await screen.findByText("Opinions unavailable right now")).toBeTruthy();
  await fireEvent.press(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText("No Opinions yet")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Give my Opinion" })).toBeTruthy();
});

it("filters using each separate cached key; hides voting, sort, and exposes reply counts as links", async () => {
  const support = { ...sample, position: "SUPPORT", body: "Support argument" };
  const { runtime } = await visit(({ path, query }) => {
    if (path.endsWith("/participation")) return json(f.participationPublished);
    if (!path.endsWith("/opinions")) return undefined;
    return page(query.get("position") === "SUPPORT" ? [support] : f.opinionPage.results);
  });
  expect(
    await screen.findByText("These are people's views, not facts about the Story. Newest first."),
  ).toBeTruthy();
  expect(await screen.findByText("This Opinion was deleted.")).toBeTruthy();
  expect(await screen.findByText("Your Opinion · Partly supports")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Edit" })).toBeTruthy();
  expect(screen.getAllByRole("link", { name: "1 reply" })).not.toHaveLength(0);
  for (const forbidden of [/pulse/i, /%/, /grouped with similar opinions/i, /share/i, /sort/i]) {
    expect(screen.queryByText(forbidden)).toBeNull();
  }
  await fireEvent.press(screen.getByRole("tab", { name: "Support" }));
  expect(await screen.findByText(support.body)).toBeTruthy();
  expect(screen.getByRole("tab", { name: "Support" })).toBeSelected();
  expect(screen.queryByText("This Opinion was deleted.")).toBeNull();
  await fireEvent.press(screen.getByRole("tab", { name: "All" }));
  expect(await screen.findByTestId("opinion-29")).toBeTruthy();
  expect(
    runtime.productCalls.filter((r) => r.path === API_THREAD && !r.query.has("position")),
  ).toHaveLength(1);
  expect(
    runtime.productCalls.filter(
      (r) => r.path === API_THREAD && r.query.get("position") === "SUPPORT",
    ),
  ).toHaveLength(1);
});

it("shows the author's removed notice without rendering an unavailable action", async () => {
  await visit(({ path }) =>
    path.endsWith("/participation") ? json(f.participationRemoved) : undefined,
  );
  expect(await screen.findByText("Your Opinion was removed.")).toBeTruthy();
  expect(await screen.findByText("Reason: SPAM")).toBeTruthy();
  expect(screen.getByText("Delete to post again.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Delete to post again." })).toBeNull();
  expect(screen.queryByText(f.participationRemoved.opinion.body)).toBeNull();
});

it.each([
  [410, "story_unavailable", "Story unavailable"],
  [404, "story_not_found", "Story not found"],
] as const)("renders the recoverable %s state", async (status, code, title) => {
  await visit(({ path }) => (path.endsWith("/opinions") ? missing(status, code) : undefined));
  expect(await screen.findByText(title)).toBeTruthy();
  expect(screen.getByRole("button", { name: "Go back" })).toBeTruthy();
});

it("keeps the previous list on refresh failure, then replaces the chain on success", async () => {
  let call = 0;
  await visit(({ path }) => {
    if (!path.endsWith("/opinions")) return undefined;
    call += 1;
    return call === 1
      ? page([sample], "old-page")
      : call === 2
        ? missing(503, "server_error")
        : page([{ ...sample, body: "Fresh opinion" }]);
  });
  expect(await screen.findByText(sample.body)).toBeTruthy();
  await fireEvent(screen.getByTestId("story-opinions-list"), "refresh");
  expect(await screen.findByText(/could not refresh Opinions/i)).toBeTruthy();
  expect(screen.getByText(sample.body)).toBeTruthy();
  await fireEvent.press(screen.getByRole("button", { name: "Try refreshing again" }));
  expect(await screen.findByText("Fresh opinion")).toBeTruthy();
  expect(screen.queryByText(sample.body)).toBeNull();
  expect(screen.queryByRole("button", { name: "Load more Opinions" })).toBeNull();
});

it("shows next-page loading and retry, then restarts an expired cursor", async () => {
  const waitPage = deferred<Response>();
  let nextCalls = 0;
  let firstCalls = 0;
  await visit(({ path, query }) => {
    if (!path.endsWith("/opinions")) return undefined;
    if (query.has("cursor"))
      return ++nextCalls === 1 ? waitPage.promise : missing(400, "invalid_cursor");
    return ++firstCalls === 1 ? page([sample], "p2") : page([{ ...sample, body: "Restarted" }]);
  });
  await fireEvent.press(await screen.findByRole("button", { name: "Load more Opinions" }));
  expect(await screen.findByText("Loading more Opinions")).toBeTruthy();
  await act(() => waitPage.resolve(missing(503, "server_error")));
  await fireEvent.press(await screen.findByRole("button", { name: "Retry more Opinions" }));
  await fireEvent.press(await screen.findByRole("button", { name: "Reload Opinions" }));
  expect(await screen.findByText("Restarted")).toBeTruthy();
  expect(await screen.findByText("You’ve reached the end of the Opinions.")).toBeTruthy();
});

it("retains at most ten pages and restarts from page one only on request", async () => {
  const { runtime } = await visit(({ path, query }) => {
    if (!path.endsWith("/opinions")) return undefined;
    const num = Number(query.get("cursor") ?? 1);
    return page([{ ...sample, id: String(num), body: `Opinion page ${num}` }], String(num + 1));
  });
  for (let i = 2; i <= 10; i++)
    await fireEvent.press(await screen.findByRole("button", { name: "Load more Opinions" }));
  const reload = await screen.findByRole("button", { name: "Reload Opinions" });
  expect(runtime.productCalls.filter((r) => r.path === API_THREAD)).toHaveLength(10);
  const state = () =>
    runtime.queryClient.getQueryData<{ pages: unknown[] }>(queryKeys.opinions("1", "45", null));
  expect(state()?.pages).toHaveLength(10);
  await fireEvent.press(reload);
  await waitFor(() => expect(state()?.pages).toHaveLength(1));
  expect(runtime.productCalls.filter((r) => r.path === API_THREAD)).toHaveLength(11);
});

it("does not carry old Opinions or participation over to the other account", async () => {
  const { runtime, app } = await visit(({ path, user }) => {
    if (path.endsWith("/participation"))
      return json(user === "reader" ? f.participationPublished : f.participationNone);
    if (path.endsWith("/opinions"))
      return page([
        { ...sample, body: user === "reader" ? "Reader-only marker" : "Other account marker" },
      ]);
    return undefined;
  });
  expect(await screen.findByText("Reader-only marker")).toBeTruthy();
  expect(await screen.findByText(/Your Opinion ·/)).toBeTruthy();
  await act(async () => {
    await runtime.controller.signIn("other", "secret-b");
  });
  if (app.pathname() !== THREAD) await act(() => router.push(storyOpinionsHref("45")));
  expect(await screen.findByText("Other account marker")).toBeTruthy();
  expect(screen.queryByText("Reader-only marker")).toBeNull();
  expect(screen.queryByText(/Your Opinion ·/)).toBeNull();
  expect(runtime.queryClient.getQueryData(queryKeys.opinions("1", "45", null))).toBeUndefined();
  expect(runtime.queryClient.getQueryData(queryKeys.participation("1", "45"))).toBeUndefined();
});

it("uses a real link when the thread route is available in the app", async () => {
  const runtime = await storedSession("reader", ({ path }) =>
    path.endsWith("/opinions") ? page([sample]) : json(f.participationNone),
  );
  const app = await renderReadingApp(runtime, THREAD, {
    "(app)/opinions/[opinionId]": () => null,
  });
  await fireEvent.press(await screen.findByRole("link", { name: "1 reply" }));
  expect(app.pathname()).toBe("/opinions/29");
});

it("opens the composer route even when a display name is needed", async () => {
  const runtime = await storedSession("reader", ({ path }) =>
    path.endsWith("/opinions")
      ? page([sample])
      : json({
          ...f.participationNone,
          can_publish: false,
          blocked_reason: "display_name_required",
        }),
  );
  const app = await renderReadingApp(runtime, THREAD, {
    "(app)/stories/[storyId]/opinions/compose": () => null,
  });
  await fireEvent.press(await screen.findByRole("button", { name: "Give my Opinion" }));
  expect(app.pathname()).toBe(`${THREAD}/compose`);
});
