import { router } from "expo-router";
import { act, fireEvent, screen, waitFor, within } from "expo-router/testing-library";

import type { RecommendationPreferences } from "@/api/types";
import { openPublisherUrl } from "@/navigation/external";
import { queryKeys } from "@/server-state/query";
import { preferencesServer, PREFERENCES, RESET } from "@/test-utils/preferencesServer";
import {
  json,
  renderReadingApp,
  storedSession,
  type ProductRequest,
} from "@/test-utils/readingApp";

import {
  AREA_LABELS,
  DATA_LICENCE_LINKS,
  DATA_LICENCES_TEXT,
  LINK_FAILED_TEXT,
  RESET_TEXT,
  RESET_WHILE_PAUSED_TEXT,
  UPDATE_APP_TEXT,
} from "../copy";

jest.mock("@/config/features", () => ({ FOR_YOU_ENABLED: true }));
jest.mock("@/navigation/external", () => ({ openPublisherUrl: jest.fn() }));

const HOME = "/personalization";
const NOTICE = "/personalization/notice";
const AREAS = "/personalization/areas";
const SEEN = { notice_seen: true } as const;

async function open(
  url: string,
  initial?: Partial<RecommendationPreferences>,
  intercept?: ReturnType<typeof preferencesServer>["intercept"],
) {
  const server = preferencesServer(initial);
  server.intercept = intercept;
  const runtime = await storedSession("reader", (request) => server.product(request));
  const app = await renderReadingApp(runtime, url);
  await waitFor(() => expect(runtime.controller.snapshot().status).toBe("authenticated"));
  const requests = (match: (request: ProductRequest) => boolean) =>
    runtime.productCalls.filter(match);
  return {
    app,
    server,
    runtime,
    reads: () => requests(({ path, method }) => path === PREFERENCES && method === "GET").length,
    writes: () =>
      requests(({ path, method }) => path === RESET || (path === PREFERENCES && method !== "GET")),
  };
}

const button = (name: string) => screen.getByRole("button", { name });
const press = async (name: string) => fireEvent.press(await screen.findByRole("button", { name }));
/** Query observers hear about a confirmed write one tick later than its promise resolves. */
const showsAreas = (text: string) =>
  waitFor(() => expect(screen.getByTestId("chosen-areas")).toHaveTextContent(text));
const area = (name: string) => screen.getByRole("checkbox", { name });
const failure = () => json({ code: "server_error", detail: "Failed." }, 503);

/** Answers the next write with a promise the test settles. */
function holdWrite(server: ReturnType<typeof preferencesServer>) {
  let settle: (response: Response) => void = () => {};
  server.intercept = (request) =>
    request.method === "GET"
      ? undefined
      : new Promise<Response>((resolve) => {
          settle = resolve;
        });
  return (response: Response) => act(async () => settle(response));
}

describe("notice", () => {
  it("explains first, records the shown version on Continue and then offers areas", async () => {
    const { app, writes } = await open(NOTICE);
    expect(await screen.findByRole("header", { name: "What Pulso never uses to order your feed" }));
    expect(writes()).toEqual([]);

    await press("Continue");

    await waitFor(() => expect(app.pathname()).toBe(AREAS));
    expect(writes().map(({ body }) => body)).toEqual([{ notice_version: 1 }]);
    expect(await screen.findByRole("button", { name: "Skip" })).toBeTruthy();
  });

  it("leads to the Feed on Not now and stores nothing", async () => {
    const { app, writes } = await open(NOTICE);
    await press("Not now");
    await waitFor(() => expect(app.pathname()).toBe("/"));
    expect(await screen.findByRole("header", { name: "Feed" })).toBeTruthy();
    expect(writes()).toEqual([]);
  });

  it("stays on a failed Continue and offers a retry", async () => {
    const { app, server, writes } = await open(NOTICE);
    server.intercept = ({ method }) => (method === "PATCH" ? failure() : undefined);
    await press("Continue");
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(app.pathname()).toBe(NOTICE);
    server.intercept = undefined;
    await press("Try again");
    await waitFor(() => expect(app.pathname()).toBe(AREAS));
    expect(writes()).toHaveLength(2);
  });

  it("goes straight back to the Feed when a new version finds areas already chosen", async () => {
    const { app } = await open(NOTICE, { areas: ["HEALTH"] });
    await press("Continue");
    await waitFor(() => expect(app.pathname()).toBe("/"));
  });

  it("never acknowledges a version whose text this app does not have", async () => {
    const { app, writes } = await open(NOTICE, { notice_version: 2 });
    expect(await screen.findByText(UPDATE_APP_TEXT)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Continue" })).toBeNull();
    await press("Show Latest");
    await waitFor(() => expect(app.pathname()).toBe("/"));
    expect(writes()).toEqual([]);
  });

  it("asks for an update when the version changes while the notice is open", async () => {
    const { server } = await open(NOTICE);
    await screen.findByRole("button", { name: "Continue" });
    server.state = { ...server.state, notice_version: 2 };
    await press("Continue");
    expect(await screen.findByText(UPDATE_APP_TEXT)).toBeTruthy();
    expect(server.state.notice_seen).toBe(false);
  });
});

describe("areas", () => {
  it("saves zero to eight areas in the fixed order", async () => {
    const { app, writes } = await open(HOME, { ...SEEN, areas: ["HEALTH"] });
    await press("Change areas");
    await waitFor(() => expect(app.pathname()).toBe(AREAS));
    expect(screen.getAllByRole("checkbox")).toHaveLength(8);
    expect(area("Health")).toBeChecked();
    await fireEvent.press(area("Technology"));
    await fireEvent.press(area("World politics"));
    expect(area("Technology")).toBeChecked();
    await press("Save areas");
    await waitFor(() => expect(app.pathname()).toBe(HOME));
    expect(writes().map(({ body }) => body)).toEqual([
      { areas: ["WORLD_POLITICS", "TECHNOLOGY", "HEALTH"] },
    ]);
    await showsAreas("World politics, Technology, Health");

    await press("Change areas");
    for (const name of ["World politics", "Technology", "Health"])
      await fireEvent.press(await screen.findByRole("checkbox", { name }));
    await press("Save areas");
    await showsAreas("No areas chosen.");
  });

  it("keeps the choices after a failed save, while the settings show the confirmed ones", async () => {
    const { app, server } = await open(HOME, SEEN);
    await press("Change areas");
    await fireEvent.press(await screen.findByRole("checkbox", { name: "Health" }));
    server.intercept = ({ method }) => (method === "PATCH" ? failure() : undefined);
    await press("Save areas");
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(app.pathname()).toBe(AREAS);
    expect(area("Health")).toBeChecked();
    expect(screen.getByTestId("chosen-areas", { includeHiddenElements: true })).toHaveTextContent(
      "No areas chosen.",
    );
    server.intercept = undefined;
    await press("Try again");
    await waitFor(() => expect(app.pathname()).toBe(HOME));
    await showsAreas("Health");
  });

  it("offers Skip exactly as visibly as Continue on first use", async () => {
    const { app, writes } = await open(`${AREAS}?from=first-use`, SEEN);
    await screen.findByRole("button", { name: "Continue" });
    expect(button("Skip")).toHaveStyle(button("Continue").props.style);
    await press("Skip");
    await waitFor(() => expect(app.pathname()).toBe("/"));
    expect(writes()).toEqual([]);
  });

  it("requires the notice first, also from a deep link", async () => {
    const { app } = await open(AREAS);
    expect(await screen.findByRole("button", { name: "Continue" })).toBeTruthy();
    expect(app.pathname()).toBe(NOTICE);
  });

  it("disables the controls while a save is in flight", async () => {
    const { server } = await open(AREAS, SEEN);
    await fireEvent.press(await screen.findByRole("checkbox", { name: "Health" }));
    const settle = holdWrite(server);
    await press("Save areas");
    await waitFor(() => expect(button("Save areas")).toBeBusy());
    expect(area("Health")).toBeDisabled();
    expect(button("Cancel")).toBeDisabled();
    await settle(failure());
    expect(area("Health")).toBeEnabled();
  });
});

describe("personalization", () => {
  it("opens from the Feed header and reads the preferences once for the session", async () => {
    const { app, reads } = await open("/", SEEN);
    await press("Personalization");
    expect(await screen.findByText("Personalization is on.")).toBeTruthy();
    await act(() => router.back());
    await press("Personalization");
    await screen.findByText("Personalization is on.");
    expect(app.pathname()).toBe(HOME);
    expect(reads()).toBe(1);
  });

  it("shows a state only after the server confirmed it", async () => {
    const { server, runtime, writes } = await open(HOME, SEEN);
    const forYou = queryKeys.forYou("1");
    runtime.queryClient.setQueryData(forYou, { pages: [], pageParams: [] });
    const settle = holdWrite(server);
    await press("Pause personalization");
    await waitFor(() => expect(button("Pause personalization")).toBeBusy());
    expect(screen.getByTestId("personalization-state")).toHaveTextContent("Personalization is on.");
    expect(button("Reset recommendations")).toBeDisabled();
    expect(runtime.queryClient.getQueryData(forYou)).toBeDefined();

    await settle(json({ ...server.state, state: "PAUSED" }));
    expect(await screen.findByText("Personalization is paused.")).toBeTruthy();
    // The order came from the earlier state, so it is dropped, not fetched again.
    expect(runtime.queryClient.getQueryState(forYou)).toBeUndefined();
    server.intercept = undefined;
    server.state = { ...server.state, state: "PAUSED" };

    await press("Resume personalization");
    expect(await screen.findByText("Personalization is on.")).toBeTruthy();
    expect(writes().map(({ body }) => body)).toEqual([{ state: "PAUSED" }, { state: "ACTIVE" }]);
  });

  it("reads the truth again after a failure that did reach the server", async () => {
    const { server } = await open(HOME, SEEN);
    await screen.findByText("Personalization is on.");
    server.intercept = ({ method }) => {
      if (method !== "PATCH") return undefined;
      server.state = { ...server.state, state: "PAUSED" };
      return failure();
    };
    await press("Pause personalization");
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(await screen.findByText("Personalization is paused.")).toBeTruthy();
  });

  it("asks for the current notice after resuming without having seen it", async () => {
    const { app } = await open(HOME, { state: "PAUSED" });
    await press("Resume personalization");
    await waitFor(() => expect(app.pathname()).toBe(NOTICE));
  });

  it("resets only after a confirmation that says what goes and what stays", async () => {
    const { writes } = await open(HOME, { ...SEEN, state: "PAUSED", areas: ["HEALTH"] });
    await press("Reset recommendations");
    expect(await screen.findByRole("header", { name: "Reset recommendations?" })).toBeTruthy();
    expect(screen.getAllByText(RESET_TEXT).length).toBeGreaterThan(0);
    expect(screen.getByText(RESET_WHILE_PAUSED_TEXT)).toBeTruthy();
    await press("Cancel");
    expect(writes()).toEqual([]);

    await press("Reset recommendations");
    await press("Reset now");
    expect(await screen.findByText("Your recommendations were reset.")).toBeTruthy();
    expect(writes().map(({ path }) => path)).toEqual([RESET]);
    await showsAreas("No areas chosen.");
    expect(screen.getByText("Personalization is paused.")).toBeTruthy();
  });

  it("keeps the confirmation open after a failed reset", async () => {
    const { server } = await open(HOME, { ...SEEN, areas: ["HEALTH"] });
    await press("Reset recommendations");
    server.intercept = ({ path }) => (path === RESET ? failure() : undefined);
    await press("Reset now");
    expect(await screen.findByRole("alert")).toBeTruthy();
    server.intercept = undefined;
    await press("Try again");
    expect(await screen.findByText("Your recommendations were reset.")).toBeTruthy();
  });

  it("points to the notice, and offers no areas, while it was not seen", async () => {
    const { app } = await open(HOME);
    await screen.findByRole("button", { name: "Read how For you works" });
    expect(screen.queryByRole("button", { name: "Change areas" })).toBeNull();
    expect(screen.getByText("Personalization has not started.")).toBeTruthy();
    expect(button("Pause personalization")).toBeEnabled();
    expect(button("Reset recommendations")).toBeEnabled();
    await press("Read how For you works");
    await waitFor(() => expect(app.pathname()).toBe(NOTICE));
  });

  it("names the training data and opens it and its licences", async () => {
    const openUrl = jest.mocked(openPublisherUrl).mockResolvedValue("opened");
    // Also before the notice was seen: the attribution does not depend on the account.
    await open(HOME);
    expect(await screen.findByText(DATA_LICENCES_TEXT)).toBeTruthy();
    for (const { label } of DATA_LICENCE_LINKS) await press(label);
    expect(openUrl.mock.calls).toEqual(DATA_LICENCE_LINKS.map(({ url }) => [url]));
    expect(screen.queryByText(LINK_FAILED_TEXT)).toBeNull();
    openUrl.mockResolvedValue("failed");
    await press(DATA_LICENCE_LINKS[0].label);
    expect(await screen.findByText(LINK_FAILED_TEXT)).toBeTruthy();
  });

  it("shows a retry when the preferences cannot be read", async () => {
    const { server } = await open(HOME, SEEN, ({ path }) =>
      path === PREFERENCES ? failure() : undefined,
    );
    expect(
      await screen.findByText("Your personalization settings could not be loaded."),
    ).toBeTruthy();
    server.intercept = undefined;
    await press("Try again");
    expect(await screen.findByText("Personalization is on.")).toBeTruthy();
  });

  it("labels every area in the fixed order", async () => {
    await open(AREAS, SEEN);
    const group = await screen.findByLabelText("Interest areas");
    expect(
      within(group)
        .getAllByRole("checkbox")
        .map((option) => option.props.accessibilityLabel),
    ).toEqual(Object.values(AREA_LABELS));
  });
});

describe("session change", () => {
  it("drops a write that finishes after its account signed out", async () => {
    const { server, runtime } = await open(HOME, SEEN);
    const settle = holdWrite(server);
    await press("Pause personalization");
    await waitFor(() => expect(button("Pause personalization")).toBeBusy());
    await act(async () => runtime.controller.logout());
    await settle(json({ ...server.state, state: "PAUSED" }));
    expect(await screen.findByText("Sign in to Pulso")).toBeTruthy();
    for (const account of ["1", "2"])
      expect(
        runtime.queryClient.getQueryData(queryKeys.recommendationPreferences(account)),
      ).toBeUndefined();
  });
});
