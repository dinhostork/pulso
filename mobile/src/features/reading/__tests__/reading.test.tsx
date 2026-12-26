import * as Linking from "expo-linking";
import { router } from "expo-router";
import { act, fireEvent, screen, waitFor } from "expo-router/testing-library";
import { AppState, type AppStateStatus } from "react-native";

import type { ReadingEvent, RecommendationPreferences } from "@/api/types";
import { preferencesServer, PREFERENCES } from "@/test-utils/preferencesServer";
import { json, renderReadingApp, storedSession, TEST_USERS } from "@/test-utils/readingApp";

jest.mock("@/config/features", () => ({ FOR_YOU_ENABLED: true }));
jest.mock("expo-crypto", () => ({ randomUUID: jest.fn(() => crypto.randomUUID()) }));
jest.mock("expo-linking", () => ({
  ...jest.requireActual("expo-linking"),
  openURL: jest.fn(async () => true),
}));

const SEEN = { notice_seen: true } as const;
const EVENTS = "/api/reading-events";

const listeners: ((state: AppStateStatus) => void)[] = [];
async function setAppState(state: AppStateStatus) {
  (AppState as { currentState: AppStateStatus }).currentState = state;
  await act(async () => {
    for (const listener of [...listeners]) listener(state);
  });
}

beforeEach(() => {
  listeners.length = 0;
  (AppState as { currentState: AppStateStatus }).currentState = "active";
  jest.spyOn(AppState, "addEventListener").mockImplementation((_type, listener) => {
    listeners.push(listener as (state: AppStateStatus) => void);
    return {
      remove: () => {
        listeners.splice(listeners.indexOf(listener as never), 1);
      },
    } as ReturnType<typeof AppState.addEventListener>;
  });
});
afterEach(() => jest.restoreAllMocks());

const advance = (ms: number) => act(() => jest.advanceTimersByTimeAsync(ms));

async function open(url: string, initial: Partial<RecommendationPreferences> = SEEN) {
  const server = preferencesServer(initial);
  const delivered: { user: string | null; event: ReadingEvent }[] = [];
  const state = { reply: undefined as (() => Response | Promise<Response>) | undefined };
  const runtime = await storedSession("reader", (request) => {
    if (request.path !== EVENTS) return server.product(request);
    if (state.reply) return state.reply();
    const { events } = request.body as { events: ReadingEvent[] };
    for (const event of events) delivered.push({ user: request.user, event });
    return json({
      results: events.map(({ event_id }) => ({ event_id, outcome: "accepted", code: null })),
    });
  });
  const app = await renderReadingApp(runtime, url);
  await waitFor(() => expect(runtime.controller.snapshot().status).toBe("authenticated"));
  return {
    app,
    server,
    runtime,
    delivered,
    state,
    facts: () =>
      delivered.map(({ event }) =>
        [event.kind, event.duration_bucket ?? event.article_id].join(" ").trim(),
      ),
  };
}

const press = async (name: string) => fireEvent.press(await screen.findByRole("button", { name }));

it("reports a Story from a deep link once, in ranges only, when the reader leaves", async () => {
  const { app, facts, delivered } = await open("/stories/45");
  await screen.findByText("Story 45 headline");
  await advance(15_000);
  await act(() => router.back());
  await waitFor(() => expect(app.pathname()).toBe("/"));
  await advance(5000);
  expect(facts()).toEqual(["STORY_OPENED", "STORY_READ FROM_10_TO_30S"]);
  for (const { event } of delivered) {
    expect(Object.keys(event).sort()).toEqual([
      "article_id",
      "duration_bucket",
      "event_id",
      "kind",
      "occurred_at",
      "policy_version",
      "reading_session_id",
      "story_id",
    ]);
  }
});

it("covers the sources in the same session and skips the time under other screens", async () => {
  const { delivered, facts } = await open("/stories/45");
  await press("View current sources");
  await screen.findByText("Article 4501 headline");
  await advance(6000);
  await act(() => router.back());
  await press("Opinions from Pulso users");
  await advance(50_000);
  await act(() => router.back());
  await act(() => router.back());
  await advance(5000);
  expect(facts()).toEqual(["STORY_OPENED", "STORY_READ UNDER_10S"]);
  expect(new Set(delivered.map(({ event }) => event.reading_session_id)).size).toBe(1);
});

it("counts on after a touch, and at most 60 seconds without one", async () => {
  const { facts } = await open("/stories/45");
  await screen.findByText("Story 45 headline");
  await advance(50_000);
  const area = screen.getByTestId("reading-detail-45");
  expect(area.props.onStartShouldSetResponderCapture()).toBe(false);
  await advance(600_000);
  await setAppState("background");
  // 50 s, then 60 s after the touch, not the ten minutes the screen stayed open.
  expect(facts()).toEqual(["STORY_OPENED", "STORY_READ FROM_30_TO_120S"]);
});

it("reports a source the browser took, and none that failed to open", async () => {
  const openURL = Linking.openURL as jest.Mock;
  openURL.mockRejectedValueOnce(new Error("no browser")).mockImplementationOnce(async () => {
    await setAppState("background");
    return true;
  });
  const { facts, runtime } = await open("/stories/45/sources");
  await screen.findByText("Article 4501 headline");
  const publication = async () =>
    fireEvent.press(await screen.findByRole("button", { name: /Open publication/ }));
  await publication();
  await screen.findByRole("alert");
  expect(runtime.reading.queue.diagnostics().queued).toBe(0);

  await publication();
  await advance(5000);
  expect(facts()).toEqual(["STORY_READ UNDER_10S", "SOURCE_OPENED 4501"]);
  await advance(600_000);
  await setAppState("active");
  await act(() => router.back());
  await advance(5000);
  expect(facts().slice(2)).toEqual(["STORY_READ UNDER_10S"]);
});

it.each([
  ["before the notice was seen", {}],
  ["while paused", { ...SEEN, state: "PAUSED" }],
  ["when the app lacks the current notice", { notice_version: 2 }],
] as const)("collects nothing %s", async (_name, initial) => {
  const { runtime } = await open("/stories/45", initial);
  await screen.findByText("Story 45 headline");
  await advance(30_000);
  await setAppState("background");
  await advance(30_000);
  expect(runtime.reading.queue.diagnostics().queued).toBe(0);
  expect(runtime.productCalls.filter(({ path }) => path === EVENTS)).toEqual([]);
});

it("collects nothing while the preferences are unknown", async () => {
  const { server, runtime } = await open("/saved");
  server.intercept = ({ path }) =>
    path === PREFERENCES ? json({ code: "server_error", detail: "x" }, 503) : undefined;
  runtime.queryClient.removeQueries();
  await act(() => router.push("/stories/45"));
  await screen.findByText("Story 45 headline");
  await advance(30_000);
  await setAppState("background");
  expect(runtime.reading.queue.diagnostics().queued).toBe(0);
});

it("records no new session while the known preferences are out of date", async () => {
  const { server, runtime } = await open("/stories/45");
  await screen.findByText("Story 45 headline");
  const queued = () => runtime.reading.queue.diagnostics().queued;
  await waitFor(() => expect(queued()).toBe(1));
  server.intercept = ({ path }) =>
    path === PREFERENCES ? json({ code: "server_error", detail: "x" }, 503) : undefined;
  await act(() => void runtime.queryClient.invalidateQueries());
  await act(() => router.back());
  await advance(30_000);
  // Only the read of the session that was already open.
  expect(queued()).toBe(2);
  await act(() => router.push("/stories/45"));
  await screen.findByText("Story 45 headline");
  await advance(30_000);
  await setAppState("background");
  expect(queued()).toBe(2);
});

it("stops in the open Story when the server says the account paused elsewhere", async () => {
  const { server, state, runtime } = await open("/stories/45");
  await screen.findByText("Story 45 headline");
  server.state = { ...server.state, state: "PAUSED" };
  state.reply = () => json({ code: "personalization_paused", detail: "x" }, 409);
  await advance(5000);
  const calls = () => runtime.productCalls.filter(({ path }) => path === EVENTS).length;
  expect(calls()).toBe(1);
  await advance(30_000);
  await act(() => router.back());
  await advance(30_000);
  expect(calls()).toBe(1);
  expect(runtime.reading.queue.size()).toBe(0);
  expect(screen.queryByRole("alert")).toBeNull();
});

it("withdraws what was not sent when the reader pauses or resets", async () => {
  const { runtime, state } = await open("/personalization");
  state.reply = () => json({ code: "server_error", detail: "x" }, 503);
  for (const [first, confirm] of [
    ["Reset recommendations", "Reset now"],
    ["Pause personalization"],
  ]) {
    await screen.findByText("Personalization is on.");
    const view = runtime.reading.tracker.view("45", "detail");
    view.setShown(true);
    view.release();
    expect(runtime.reading.queue.size()).toBe(2);
    await press(first);
    if (confirm) await press(confirm);
    await waitFor(() => expect(runtime.reading.queue.size()).toBe(0));
  }
});

it("never delays or disturbs reading while delivery hangs", async () => {
  const { app, state } = await open("/stories/45");
  state.reply = () => new Promise<Response>(() => {});
  await screen.findByText("Story 45 headline");
  await advance(6000);
  await act(() => router.back());
  await waitFor(() => expect(app.pathname()).toBe("/"));
  expect(screen.queryByRole("alert")).toBeNull();
});

it("ends the session of one account before another signs in", async () => {
  const { delivered, runtime } = await open("/stories/45");
  await screen.findByText("Story 45 headline");
  await advance(1000);
  await act(() => runtime.controller.logout());
  await act(() => runtime.controller.signIn("other", TEST_USERS.other.password));
  await advance(60_000);
  expect(delivered.filter(({ user }) => user === "other")).toEqual([]);
  expect(delivered).toEqual([]);
});
