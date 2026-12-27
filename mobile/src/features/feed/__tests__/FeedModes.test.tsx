import { router } from "expo-router";
import { act, fireEvent, screen, waitFor, within } from "expo-router/testing-library";
import { AccessibilityInfo, AppState } from "react-native";

import type { FeedImpressionEvent, RecommendationPreferences } from "@/api/types";
import {
  DISMISSED_TEXT,
  END_OF_SELECTION_TEXT,
  FOR_YOU_FAILED_TEXT,
  NO_SIGNALS_TEXT,
  NOT_DISMISSED_TEXT,
  NOT_UNDONE_TEXT,
  PAUSED_TEXT,
  SELECTION_EXPIRED_TEXT,
  UPDATE_APP_TEXT,
} from "@/features/recommendation/copy";
import { hostNodes } from "@/test-utils/hostNodes";
import { preferencesServer, PREFERENCES } from "@/test-utils/preferencesServer";
import {
  json,
  renderReadingApp,
  storedSession,
  TEST_USERS,
  type ProductRequest,
} from "@/test-utils/readingApp";
import {
  deferred,
  feedPage,
  forYouCard,
  forYouPage,
  storyCard,
  type Deferred,
} from "@/test-utils/stories";

jest.mock("expo-crypto", () => ({ randomUUID: jest.fn(() => crypto.randomUUID()) }));

const FOR_YOU = "/api/feed/for-you";
const DISMISSAL = /^\/api\/recommendation\/dismissals\/(\d+)$/;
const NOTICE = "/personalization/notice";
const SEEN = { notice_seen: true } as const;
const failure = (code = "server_error", status = 503) => json({ code, detail: "Failed." }, status);

type Answer = Response | Promise<Response> | undefined;

/** Preferences, both orders and dismissals; `answer` may reply to a request first. */
async function open(initial: Partial<RecommendationPreferences> = SEEN, url = "/") {
  const server = {
    preferences: preferencesServer(initial),
    forYou: { "": forYouPage([forYouCard("5"), forYouCard("4")]) } as Record<string, unknown>,
    latest: feedPage([storyCard("9"), storyCard("5")]) as unknown,
    answer: undefined as ((request: ProductRequest) => Answer) | undefined,
    impressions: [] as FeedImpressionEvent[],
  };
  const runtime = await storedSession("reader", (request) => {
    const { path, query, method, body } = request;
    const answer = server.answer?.(request);
    if (answer) return answer;
    if (path === FOR_YOU) return json(server.forYou[query.get("cursor") ?? ""]);
    if (path === "/api/feed") return json(server.latest);
    const dismissal = DISMISSAL.exec(path);
    if (dismissal) {
      return method === "DELETE"
        ? new Response(null, { status: 204 })
        : json({
            story_id: dismissal[1],
            dismissed: true,
            dismissed_at: "2026-12-24T10:00:00Z",
          });
    }
    if (path.startsWith("/api/bookmarks/"))
      return json({ story_id: path.slice(15), bookmarked: true, saved_at: "2026-12-24T10:00:00Z" });
    if (path === "/api/feed-impressions") {
      const { events } = body as { events: FeedImpressionEvent[] };
      server.impressions.push(...events);
      return json({
        results: events.map(({ event_id }) => ({ event_id, outcome: "accepted", code: null })),
      });
    }
    return server.preferences.product(request);
  });
  const app = await renderReadingApp(runtime, url);
  await waitFor(() => expect(runtime.controller.snapshot().status).toBe("authenticated"));
  const calls = (path: string | RegExp) =>
    runtime.productCalls.filter((call) =>
      typeof path === "string" ? call.path === path : path.test(call.path),
    );
  return { app, server, runtime, calls };
}

const tab = (name: string) => screen.getByRole("tab", { name });
const choose = async (name: string) => fireEvent.press(await screen.findByRole("tab", { name }));
const press = async (name: string) => fireEvent.press(await screen.findByRole("button", { name }));
const endReached = (id = "for-you-list") =>
  fireEvent(screen.getByTestId(id), "endReached", { distanceFromEnd: 0 });
const pullToRefresh = async () => {
  const controls = hostNodes().filter((node) => node.type === "RCTRefreshControl");
  await fireEvent(controls[0], "refresh");
};
const holdOnce = (
  server: { answer?: (request: ProductRequest) => Answer },
  matches: (request: ProductRequest) => boolean,
): Deferred<Response> => {
  const gate = deferred<Response>();
  server.answer = (request) => {
    if (!matches(request)) return undefined;
    server.answer = undefined;
    return gate.promise;
  };
  return gate;
};

afterEach(() => {
  jest.useRealTimers();
  jest.restoreAllMocks();
});

describe("modes", () => {
  it("starts on For you and requests only the mode on screen", async () => {
    const { calls } = await open();
    expect(await screen.findByTestId("for-you-card-5")).toBeTruthy();
    expect(tab("For you")).toBeSelected();
    expect(tab("Latest")).not.toBeSelected();
    expect(calls("/api/feed")).toHaveLength(0);

    await choose("Latest");
    expect(await screen.findByTestId("story-card-9")).toBeTruthy();
    expect(tab("Latest")).toBeSelected();
    expect(screen.queryByTestId("for-you-card-5")).toBeNull();
    // Latest gives no reason and offers no dismissal.
    expect(screen.queryByText("Recent")).toBeNull();
    expect(screen.queryByRole("button", { name: "Not interested" })).toBeNull();

    await choose("For you");
    expect(await screen.findByTestId("for-you-card-4")).toBeTruthy();
    expect(screen.queryByTestId("story-card-9")).toBeNull();
    expect(calls(FOR_YOU)).toHaveLength(1);
    expect(calls("/api/feed")).toHaveLength(1);
  });

  it("keeps each list mounted, so its scroll position survives a switch", async () => {
    await open();
    const forYou = await screen.findByTestId("for-you-list");
    await choose("Latest");
    await screen.findByTestId("feed-list");
    expect(screen.getByTestId("for-you-list", { includeHiddenElements: true })).toBe(forYou);
  });

  it("never loads more of the mode that is covered", async () => {
    const { server, calls } = await open(SEEN, "/saved");
    server.forYou[""] = forYouPage([forYouCard("5")], "c1");
    await fireEvent.press(screen.getByTestId("tab-feed"));
    await screen.findByTestId("for-you-list");
    await choose("Latest");
    await screen.findByTestId("feed-list");
    await fireEvent(
      screen.getByTestId("for-you-list", { includeHiddenElements: true }),
      "endReached",
      { distanceFromEnd: 0 },
    );
    expect(calls(FOR_YOU)).toHaveLength(1);
  });

  it("follows each mode's own cursor", async () => {
    const { server, calls } = await open(SEEN, "/saved");
    server.forYou = {
      "": forYouPage([forYouCard("5")], "f1"),
      f1: forYouPage([forYouCard("3")]),
    };
    server.latest = feedPage([storyCard("9")]);
    await fireEvent.press(screen.getByTestId("tab-feed"));
    await screen.findByTestId("for-you-card-5");
    await choose("Latest");
    await screen.findByTestId("story-card-9");
    await choose("For you");
    await screen.findByTestId("for-you-card-5");
    await endReached();
    expect(await screen.findByTestId("for-you-card-3")).toBeTruthy();
    expect(calls(FOR_YOU).map(({ query }) => query.get("cursor"))).toEqual([null, "f1"]);
    expect(calls("/api/feed").map(({ query }) => query.get("cursor"))).toEqual([null]);
  });

  it("keeps the last choice while other screens open, and forgets it at sign-out", async () => {
    const { app, runtime } = await open();
    await choose("Latest");
    await fireEvent.press(await screen.findByTestId("story-open-9"));
    await waitFor(() => expect(app.pathname()).toBe("/stories/9"));
    await act(() => router.back());
    await waitFor(() => expect(tab("Latest")).toBeSelected());

    await act(() => runtime.controller.logout());
    await act(() => runtime.controller.signIn("other", TEST_USERS.other.password));
    await waitFor(() => expect(tab("For you")).toBeSelected());
  });

  it("groups the options for a screen reader, each at least 44 points high", async () => {
    await open();
    const control = await screen.findByLabelText("Feed order");
    const options = within(control).getAllByRole("tab");
    expect(options).toHaveLength(2);
    expect(control).toHaveStyle({ flexWrap: "wrap" });
    for (const option of options) {
      expect(option).toHaveStyle({ minHeight: 44 });
      expect(option).not.toHaveStyle({ height: expect.anything() });
    }
  });
});

describe("reasons", () => {
  it("explains each card in general words", async () => {
    const { server } = await open(SEEN, "/saved");
    server.forYou[""] = forYouPage([
      forYouCard("1", { reason: "INTEREST_AREA", area: "TECHNOLOGY" }),
      forYouCard("2", { reason: "SIMILAR_TO_DISCUSSED", area: null }),
      forYouCard("3", { reason: "EXPLORATION", area: null }),
    ]);
    await fireEvent.press(screen.getByTestId("tab-feed"));
    expect(await screen.findByTestId("for-you-reason-1")).toHaveTextContent(
      "Close to your interest in Technology",
    );
    expect(screen.getByTestId("for-you-reason-2")).toHaveTextContent(
      "Similar to Stories you discussed",
    );
    // The reason is part of what a screen reader announces for the card.
    expect(
      within(screen.getByTestId("for-you-open-3")).getByTestId("for-you-reason-3"),
    ).toBeTruthy();
  });

  it("gives no reason without signals and invites the reader to add some", async () => {
    const { app, server } = await open(SEEN, "/saved");
    server.forYou[""] = forYouPage([forYouCard("5", null), forYouCard("4", null)]);
    await fireEvent.press(screen.getByTestId("tab-feed"));
    expect(await screen.findByText(NO_SIGNALS_TEXT)).toBeTruthy();
    expect(screen.queryByTestId("for-you-reason-5")).toBeNull();
    await press("Choose areas");
    await waitFor(() => expect(app.pathname()).toBe("/personalization/areas"));
  });
});

describe("not interested", () => {
  it("hides the card at once, moves the screen reader to it and offers Undo", async () => {
    const focus = jest.spyOn(AccessibilityInfo, "sendAccessibilityEvent");
    const { server, calls } = await open();
    await screen.findByTestId("for-you-card-5");
    const gate = holdOnce(server, ({ path }) => DISMISSAL.test(path));
    await fireEvent.press(screen.getByTestId("for-you-dismiss-5"));

    const place = await screen.findByTestId("for-you-dismissed-5");
    expect(screen.queryByTestId("for-you-card-5")).toBeNull();
    expect(within(place).getByText(DISMISSED_TEXT)).toBeTruthy();
    // Otherwise the focus falls on "Not interested" of the next card.
    await waitFor(() => expect(focus).toHaveBeenCalledWith(expect.anything(), "focus"));
    expect(focus).toHaveBeenCalledTimes(1);
    expect(within(place).getByRole("button", { name: "Undo" })).toBeBusy();
    await act(async () =>
      gate.resolve(json({ story_id: "5", dismissed: true, dismissed_at: "2026-12-24T10:00:00Z" })),
    );
    await waitFor(() => expect(screen.getByRole("button", { name: "Undo" })).toBeEnabled());

    await press("Undo");
    expect(await screen.findByTestId("for-you-card-5")).toBeTruthy();
    expect(calls(DISMISSAL).map(({ method, path }) => [method, path.split("/").pop()])).toEqual([
      ["PUT", "5"],
      ["DELETE", "5"],
    ]);
  });

  it("restores the card and says so when the write fails", async () => {
    const { server, calls } = await open();
    await screen.findByTestId("for-you-card-5");
    server.answer = ({ path }) => (DISMISSAL.test(path) ? failure() : undefined);
    await fireEvent.press(screen.getByTestId("for-you-dismiss-5"));
    expect(await screen.findByText(NOT_DISMISSED_TEXT)).toBeTruthy();
    expect(screen.getByTestId("for-you-card-5")).toBeTruthy();

    server.answer = undefined;
    await fireEvent.press(screen.getByTestId("for-you-dismiss-5"));
    expect(await screen.findByTestId("for-you-dismissed-5")).toBeTruthy();
    expect(screen.queryByText(NOT_DISMISSED_TEXT)).toBeNull();
    expect(calls(DISMISSAL)).toHaveLength(2);
  });

  it("keeps the card hidden when Undo fails", async () => {
    const { server } = await open();
    await screen.findByTestId("for-you-card-5");
    await fireEvent.press(screen.getByTestId("for-you-dismiss-5"));
    await waitFor(() => expect(screen.getByRole("button", { name: "Undo" })).toBeEnabled());
    server.answer = ({ method }) => (method === "DELETE" ? failure() : undefined);
    await press("Undo");
    expect(await screen.findByText(NOT_UNDONE_TEXT)).toBeTruthy();
    expect(screen.queryByTestId("for-you-card-5")).toBeNull();
  });

  it("does not bring the card back on a later page or a refresh that still has it", async () => {
    const { server, calls } = await open(SEEN, "/saved");
    server.forYou = {
      "": forYouPage([forYouCard("5"), forYouCard("4")], "f1"),
      f1: forYouPage([forYouCard("5"), forYouCard("3")]),
    };
    await fireEvent.press(screen.getByTestId("tab-feed"));
    await fireEvent.press(await screen.findByTestId("for-you-dismiss-5"));
    await screen.findByTestId("for-you-dismissed-5");
    await endReached();
    await screen.findByTestId("for-you-card-3");
    expect(screen.queryByTestId("for-you-card-5")).toBeNull();
    await pullToRefresh();
    await waitFor(() => expect(calls(FOR_YOU)).toHaveLength(3));
    await waitFor(() => expect(screen.queryByTestId("for-you-card-3")).toBeNull());
    expect(screen.queryByTestId("for-you-card-5")).toBeNull();
  });

  it("changes nothing in Latest", async () => {
    await open();
    await fireEvent.press(await screen.findByTestId("for-you-dismiss-5"));
    await screen.findByTestId("for-you-dismissed-5");
    await choose("Latest");
    expect(await screen.findByTestId("story-card-5")).toBeTruthy();
  });
});

describe("notice", () => {
  it("opens before For you; Not now shows Latest, and For you asks again", async () => {
    const { app, calls } = await open({});
    await waitFor(() => expect(app.pathname()).toBe(NOTICE));
    expect(calls(FOR_YOU)).toHaveLength(0);
    expect(calls("/api/feed")).toHaveLength(0);

    await press("Not now");
    await waitFor(() => expect(app.pathname()).toBe("/"));
    expect(await screen.findByTestId("story-card-9")).toBeTruthy();
    expect(tab("Latest")).toBeSelected();

    await choose("For you");
    await waitFor(() => expect(app.pathname()).toBe(NOTICE));
    expect(calls(FOR_YOU)).toHaveLength(0);
  });

  it("treats going back as Not now instead of opening the notice again", async () => {
    const { app } = await open({});
    await waitFor(() => expect(app.pathname()).toBe(NOTICE));
    await act(() => router.back());
    await waitFor(() => expect(app.pathname()).toBe("/"));
    expect(await screen.findByTestId("story-card-9")).toBeTruthy();
    expect(app.pathname()).toBe("/");
  });

  it("continues to the areas and then to For you", async () => {
    const { app } = await open({});
    await press("Continue");
    await waitFor(() => expect(app.pathname()).toBe("/personalization/areas"));
    await press("Skip");
    await waitFor(() => expect(app.pathname()).toBe("/"));
    expect(await screen.findByTestId("for-you-card-5")).toBeTruthy();
    expect(tab("For you")).toBeSelected();
  });

  it("asks for an update when the app has no text for the notice", async () => {
    const { app, calls } = await open({ notice_version: 2 });
    expect(await screen.findByText(UPDATE_APP_TEXT)).toBeTruthy();
    expect(app.pathname()).toBe("/");
    await press("Show Latest");
    expect(await screen.findByTestId("story-card-9")).toBeTruthy();
    expect(calls(FOR_YOU)).toHaveLength(0);
  });
});

describe("paused", () => {
  it("shows Latest only, says why and resumes into For you", async () => {
    const { calls, server } = await open({ ...SEEN, state: "PAUSED" });
    expect(await screen.findByText(PAUSED_TEXT)).toBeTruthy();
    expect(await screen.findByTestId("story-card-9")).toBeTruthy();
    expect(screen.queryByRole("tab", { name: "For you" })).toBeNull();
    expect(calls(FOR_YOU)).toHaveLength(0);

    server.answer = ({ method }) => (method === "PATCH" ? failure() : undefined);
    await press("Resume");
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByText(PAUSED_TEXT)).toBeTruthy();
    server.answer = undefined;
    await press("Resume");
    expect(await screen.findByTestId("for-you-card-5")).toBeTruthy();
    expect(screen.queryByText(PAUSED_TEXT)).toBeNull();
  });

  it.each([
    ["personalization_paused", { state: "PAUSED" }],
    ["notice_required", { notice_seen: false }],
  ] as const)("follows a %s answer caused by another device", async (code, changed) => {
    const { app, server } = await open();
    await screen.findByTestId("for-you-card-5");
    server.preferences.state = { ...server.preferences.state, ...changed };
    server.answer = ({ path }) => (path === FOR_YOU ? failure(code, 409) : undefined);
    await pullToRefresh();
    if (code === "personalization_paused")
      expect(await screen.findByText(PAUSED_TEXT)).toBeTruthy();
    else await waitFor(() => expect(app.pathname()).toBe(NOTICE));
  });
});

describe("failures", () => {
  it("says For you failed, retries it, and shows Latest only on request", async () => {
    const { server, calls } = await open(SEEN, "/saved");
    server.answer = ({ path }) => (path === FOR_YOU ? failure() : undefined);
    await fireEvent.press(screen.getByTestId("tab-feed"));
    expect(await screen.findByRole("alert")).toHaveTextContent(FOR_YOU_FAILED_TEXT);
    expect(calls("/api/feed")).toHaveLength(0);

    await press("Try again");
    await waitFor(() => expect(calls(FOR_YOU)).toHaveLength(2));
    expect(await screen.findByText(FOR_YOU_FAILED_TEXT)).toBeTruthy();
    await press("Show Latest");
    expect(await screen.findByTestId("story-card-9")).toBeTruthy();
    expect(tab("Latest")).toBeSelected();
  });

  it("says so when the preferences cannot be read, and still offers Latest", async () => {
    const { server, calls } = await open(SEEN, "/saved");
    server.answer = ({ path }) => (path === PREFERENCES ? failure() : undefined);
    await fireEvent.press(screen.getByTestId("tab-feed"));
    expect(await screen.findByText(FOR_YOU_FAILED_TEXT)).toBeTruthy();
    server.answer = undefined;
    await press("Try again");
    expect(await screen.findByTestId("for-you-card-5")).toBeTruthy();
    expect(calls("/api/feed")).toHaveLength(0);
  });

  it("keeps the cards when a refresh fails", async () => {
    const { server } = await open();
    await screen.findByTestId("for-you-card-5");
    server.answer = ({ path }) => (path === FOR_YOU ? failure() : undefined);
    await pullToRefresh();
    expect(await screen.findByText(/^For you could not be refreshed\./)).toBeTruthy();
    expect(screen.getByTestId("for-you-card-5")).toBeTruthy();
  });

  it("offers a new selection or Latest at the end and after expiry", async () => {
    const { server, calls } = await open();
    expect(await screen.findByText(END_OF_SELECTION_TEXT)).toBeTruthy();
    server.forYou[""] = forYouPage([forYouCard("8")], "f1");
    await press("Refresh");
    expect(await screen.findByTestId("for-you-card-8")).toBeTruthy();
    expect(calls(FOR_YOU)).toHaveLength(2);

    server.answer = ({ query }) =>
      query.get("cursor") === "f1" ? failure("invalid_cursor", 400) : undefined;
    await endReached();
    expect(await screen.findByText(SELECTION_EXPIRED_TEXT)).toBeTruthy();
    await press("Show Latest");
    expect(await screen.findByTestId("story-card-9")).toBeTruthy();
  });
});

describe("shared state", () => {
  it("starts a new selection after the reader changed their areas", async () => {
    const { calls, server } = await open();
    await screen.findByTestId("for-you-card-5");
    await press("Personalization");
    await press("Change areas");
    await fireEvent.press(await screen.findByRole("checkbox", { name: "Health" }));
    server.forYou[""] = forYouPage([forYouCard("7")]);
    await press("Save areas");
    await screen.findByText("Personalization is on.");
    // Not requested under another screen; only once the reader is back.
    await act(() => jest.advanceTimersByTimeAsync(1000));
    expect(calls(FOR_YOU)).toHaveLength(1);
    await act(() => router.back());
    expect(await screen.findByTestId("for-you-card-7")).toBeTruthy();
    expect(calls(FOR_YOU)).toHaveLength(2);
    expect(screen.queryByTestId("for-you-card-5")).toBeNull();
  });

  it("shows a confirmed save in both modes", async () => {
    await open();
    await choose("Latest");
    await screen.findByTestId("story-card-5");
    await choose("For you");
    await fireEvent.press(await screen.findByTestId("for-you-bookmark-5"));
    await waitFor(() =>
      expect(within(screen.getByTestId("for-you-card-5")).getByText("Saved")).toBeTruthy(),
    );
    await choose("Latest");
    expect(within(await screen.findByTestId("story-card-5")).getByText("Saved")).toBeTruthy();
  });
});

describe("impressions", () => {
  beforeEach(() => {
    (AppState as { currentState: string }).currentState = "active";
  });
  const layout = (y: number, height: number) => ({
    nativeEvent: { layout: { x: 0, y, width: 360, height } },
  });
  async function see(list: string, storyIds: string[]) {
    const view = within(screen.getByTestId(list));
    for (const [index, id] of storyIds.entries())
      await fireEvent(view.getByTestId(`feed-cell-${id}`), "layout", layout(index * 316, 300));
    await fireEvent(screen.getByTestId(list), "layout", layout(0, 800));
  }
  const advance = (ms: number) => act(() => jest.advanceTimersByTimeAsync(ms));

  it("reports each mode on its own surface, in its own feed session", async () => {
    const { server } = await open();
    await screen.findByTestId("for-you-card-5");
    jest.useFakeTimers({ now: new Date("2026-12-24T10:06:00Z") });
    await see("for-you-list", ["5", "4"]);
    await advance(1000);
    await choose("Latest");
    await screen.findByTestId("story-card-9");
    await see("feed-list", ["9", "5"]);
    await advance(1000);
    await advance(5000);

    const sessions = new Map<string, Set<string>>();
    const seen = server.impressions.map(({ surface, story_id, feed_session_id }) => {
      sessions.set(surface, (sessions.get(surface) ?? new Set()).add(feed_session_id));
      return `${surface} ${story_id}`;
    });
    expect(seen).toEqual(["FOR_YOU_FEED 5", "FOR_YOU_FEED 4", "HOME_FEED 9", "HOME_FEED 5"]);
    const [forYou, latest] = [...sessions.values()].map((ids) => [...ids]);
    expect(forYou).toHaveLength(1);
    expect(latest).toHaveLength(1);
    expect(forYou[0]).not.toBe(latest[0]);
  });

  it("reports nothing for the covered mode or for a dismissed card", async () => {
    const { server } = await open();
    await screen.findByTestId("for-you-card-5");
    jest.useFakeTimers({ now: new Date("2026-12-24T10:06:00Z") });
    await see("for-you-list", ["5", "4"]);
    await advance(300);
    await fireEvent.press(screen.getByTestId("for-you-dismiss-5"));
    await screen.findByTestId("for-you-dismissed-5");
    await see("for-you-list", ["5"]);
    await advance(300);
    await choose("Latest");
    await screen.findByTestId("story-card-9");
    await advance(30_000);
    expect(server.impressions).toEqual([]);

    await choose("For you");
    await screen.findByTestId("for-you-card-4");
    await advance(1000);
    await advance(5000);
    expect(server.impressions.map(({ story_id, position }) => [story_id, position])).toEqual([
      ["4", 1],
    ]);
  });
});
