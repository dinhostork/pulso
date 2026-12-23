import { router } from "expo-router";
import { act, fireEvent, screen, waitFor, within } from "expo-router/testing-library";

import { perspectiveHref } from "@/navigation/routes";
import { queryKeys } from "@/server-state/query";
import { refreshControl } from "@/test-utils/hostNodes";
import { opinionEngineFixtures as engine } from "@/test-utils/opinionEngineFixtures";
import { opinionCoreFixtures as f } from "@/test-utils/opinionFixtures";
import {
  json,
  readingProduct,
  renderReadingApp,
  storedSession,
  type ProductRequest,
} from "@/test-utils/readingApp";
import { deferred } from "@/test-utils/stories";

import { COUNTERPOINT_PEOPLE, counterpointLine } from "../PerspectiveScreen";

jest.mock("expo-crypto", () => ({
  randomUUID: () => jest.requireActual("node:crypto").randomUUID(),
}));

const PULSE = "/stories/45/pulse";
const API_PULSE = `/api${PULSE}`;
const DETAIL = "/perspectives/301";
const API_DETAIL = `/api${DETAIL}`;
const API_MEMBERS = `${API_DETAIL}/opinions`;
const COUNTER = "/perspectives/303";
const API_COUNTER = `/api${COUNTER}`;
const error = (status: number, code: string) => json({ code, detail: "Test response." }, status);

const SUPPORT_REF = {
  id: "301",
  position: "SUPPORT",
  label_terms: ["access", "rural clinics", "waiting times"],
  label_kind: "SYSTEM_KEY_TERMS",
  member_count: 4,
  has_counterpoint: true,
};
/** Perspective 303 of pulse.json: 301 and 303 are each other's counterpoint. */
const counter = {
  ...engine.perspective,
  id: "303",
  position: "OPPOSE",
  label_terms: ["cost", "public budget", "taxes"],
  representatives: [],
  counterpoint: SUPPORT_REF,
  counterpoint_of: [],
  viewer: { is_member: false },
};
const emptyMembers = { results: [], next_cursor: null, ordering: "perspective_similarity_desc_v1" };
const members = engine.perspectiveMembers;
const [m31, m32, m33, m34] = members.results;

type Handler = (request: ProductRequest) => Response | Promise<Response> | undefined;
async function visit(handler?: Handler, initialUrl = DETAIL) {
  const runtime = await storedSession(
    "reader",
    (request) => {
      const response = handler?.(request);
      if (response) return response;
      if (request.path === API_PULSE) return json(engine.pulse);
      if (request.path === API_DETAIL) return json(engine.perspective);
      if (request.path === API_MEMBERS) return json(members);
      if (request.path === API_COUNTER) return json(counter);
      if (request.path === `${API_COUNTER}/opinions`) return json(emptyMembers);
      if (request.path.endsWith("/participation")) return json(f.participationNone);
      return readingProduct(request);
    },
    { reader: "Reader" },
  );
  const app = await renderReadingApp(runtime, initialUrl);
  await waitFor(() => expect(runtime.controller.snapshot().status).toBe("authenticated"));
  return { runtime, app };
}

type Runtime = Awaited<ReturnType<typeof visit>>["runtime"];
const reads = (runtime: Runtime, path: string) =>
  runtime.productCalls.filter((call) => call.path === path);
const memberRow = (runtime: Runtime, id: string) =>
  runtime.queryClient
    .getQueryData<{ pages: { results: { id: string }[] }[] }>(
      queryKeys.perspectiveMembers("1", "301"),
    )
    ?.pages.flatMap((page) => page.results)
    .find((row) => row.id === id);
const list = (id = "301") => screen.findByTestId(`perspective-${id}-list`);

describe("navigation", () => {
  it("opens from the Pulse; back returns to the Pulse", async () => {
    const { app } = await visit(undefined, PULSE);
    const row = await screen.findByTestId("perspective-301");
    await fireEvent.press(
      within(row).getByRole("link", {
        name: "Open Perspective: access, rural clinics, waiting times",
      }),
    );
    await waitFor(() => expect(app.pathname()).toBe(DETAIL));
    expect(await list()).toBeTruthy();
    await act(() => router.back());
    await waitFor(() => expect(app.pathname()).toBe(PULSE));
    expect(screen.getByTestId("pulse-distribution")).toBeTruthy();
  });

  it("opens a cold deep link with Feed beneath it", async () => {
    const { app } = await visit();
    await list();
    await act(() => router.back());
    await waitFor(() => expect(app.pathname()).toBe("/"));
    expect(await screen.findByRole("header", { name: "Feed" })).toBeTruthy();
  });

  it("goes to the counterpoint and back to the same Perspective, list and position intact", async () => {
    const { runtime, app } = await visit(({ path, query }) =>
      path === API_MEMBERS
        ? json(
            query.get("cursor") === "page-2"
              ? { ...members, results: [m34], next_cursor: null }
              : { ...members, results: [m31, m32, m33], next_cursor: "page-2" },
          )
        : undefined,
    );
    const first = await list();
    await fireEvent.press(await screen.findByRole("button", { name: "Load more Opinions" }));
    expect(await within(first).findByTestId("opinion-34")).toBeTruthy();
    await fireEvent.scroll(first, {
      nativeEvent: {
        contentOffset: { x: 0, y: 640 },
        contentSize: { width: 400, height: 2400 },
        layoutMeasurement: { width: 400, height: 800 },
      },
    });

    const card = within(first).getByTestId("perspective-counterpoint");
    expect(card.props.accessibilityLabel).toBe(
      "Counterpoint: people who oppose. cost, public budget, taxes, system label. 4 Opinions",
    );
    expect(card.props.accessibilityHint).toBe("Opens the Perspective of people who oppose");
    await fireEvent.press(card);
    await waitFor(() => expect(app.pathname()).toBe(COUNTER));
    const second = await list("303");
    expect(within(second).getByText("Position: Oppose")).toBeTruthy();
    const back = within(second).getByTestId("perspective-counterpoint");
    expect(back.props.accessibilityHint).toBe("Opens the Perspective of people who support");
    expect(within(second).getByText(counterpointLine("SUPPORT"))).toBeTruthy();

    await act(() => router.back());
    await waitFor(() => expect(app.pathname()).toBe(DETAIL));
    // The first screen was kept, not rebuilt: the same list with its loaded pages, no re-read.
    expect(screen.getByTestId("perspective-301-list")).toBe(first);
    expect(within(first).getByTestId("opinion-34")).toBeTruthy();
    expect(reads(runtime, API_DETAIL)).toHaveLength(1);
    expect(reads(runtime, API_MEMBERS)).toHaveLength(2);
  });
});

describe("perspective.json", () => {
  it("shows the system label, position, size and the viewer's membership", async () => {
    await visit();
    const view = await list();
    const terms = within(view).getByLabelText(
      "access, rural clinics, waiting times, system label, not written by a person",
    );
    expect(within(terms).getByText("System label · not written by a person")).toBeTruthy();
    expect(within(view).getByText("Position: Support")).toBeTruthy();
    expect(within(view).getByTestId("perspective-grouped")).toHaveTextContent(
      "Grouped by Pulso from 4 Opinions",
    );
    expect(within(view).getByText("Your Opinion is in this Perspective.")).toBeTruthy();
    expect(within(view).queryByText("Updating Perspectives…")).toBeNull();
  });

  it("shows up to three representatives as Phase 4 rows with marks, report and replies", async () => {
    await visit();
    const representatives = within(await list()).getByTestId("perspective-representatives");
    for (const id of ["31", "32", "33"])
      expect(within(representatives).getByTestId(`opinion-${id}`)).toBeTruthy();
    expect(within(representatives).queryByTestId("opinion-34")).toBeNull();
    const rui = within(representatives).getByTestId("opinion-32");
    expect(within(rui).getByRole("button", { name: "Represents me" })).toBeTruthy();
    expect(within(rui).getByText("1 says this represents them")).toBeTruthy();
    expect(within(rui).getByRole("button", { name: "Opinion options" })).toBeTruthy();
    expect(within(rui).getByRole("link", { name: "0 replies" })).toBeTruthy();
  });

  it("lists every member Opinion in similarity order", async () => {
    await visit();
    const view = await list();
    await within(view).findByTestId("opinion-34");
    const ids = within(view)
      .getAllByTestId(/^opinion-\d+$/)
      .map((node) => node.props.testID);
    // Representatives first (31–33), then the four members in server order.
    expect(ids).toEqual([
      "opinion-31",
      "opinion-32",
      "opinion-33",
      ...members.results.map((m) => `opinion-${m.id}`),
    ]);
    expect(
      within(view).getByText("You’ve reached the end of this Perspective’s Opinions."),
    ).toBeTruthy();
  });

  it("shows a mutual counterpoint once, on its card", async () => {
    await visit();
    const view = await list();
    expect(within(view).getByTestId("perspective-counterpoint")).toBeTruthy();
    expect(within(view).queryByTestId("perspective-counterpoint-of")).toBeNull();
  });

  it("shows the counterpoint card and another incoming Counterpoint of link", async () => {
    await visit(({ path }) =>
      path === API_DETAIL
        ? json({
            ...engine.perspective,
            counterpoint_of: [{ ...engine.perspective.counterpoint, id: "304" }],
          })
        : undefined,
    );
    const view = await list();
    const card = within(view).getByTestId("perspective-counterpoint");
    expect(within(card).getByText("A view on the same point from people who oppose")).toBeTruthy();
    expect(within(card).getByText("cost · public budget · taxes")).toBeTruthy();
    expect(within(card).getByText("4 Opinions")).toBeTruthy();
    const incoming = within(view).getByTestId("perspective-counterpoint-of-304");
    expect(incoming.props.accessibilityLabel).toBe(
      "Counterpoint of: people who oppose. cost, public budget, taxes, system label. 4 Opinions",
    );
    expect(within(incoming).getByText("From people who oppose")).toBeTruthy();
  });

  it("never claims a rebuttal or a verdict", async () => {
    await visit();
    const view = await list();
    for (const forbidden of [/refut/i, /debunk/i, /correct/i, /wrong/i, /right\b/i]) {
      expect(within(view).queryByText(forbidden)).toBeNull();
      expect(within(view).queryByLabelText(forbidden)).toBeNull();
    }
    for (const value of Object.values(COUNTERPOINT_PEOPLE))
      expect(value).not.toMatch(/refut|debunk|correct/i);
  });
});

it("perspective-viewer-b.json shows no membership line", async () => {
  await visit(({ path }) => (path === API_DETAIL ? json(engine.perspectiveOther) : undefined));
  const view = await list();
  expect(within(view).getByTestId("perspective-grouped")).toBeTruthy();
  expect(within(view).queryByText("Your Opinion is in this Perspective.")).toBeNull();
});

it("shows no counterpoint card and no placeholder without a counterpoint", async () => {
  await visit(({ path }) =>
    path === API_DETAIL
      ? json({ ...engine.perspective, counterpoint: null, counterpoint_of: [] })
      : undefined,
  );
  const view = await list();
  expect(within(view).queryByTestId("perspective-counterpoint")).toBeNull();
  expect(within(view).queryByTestId("perspective-counterpoint-of")).toBeNull();
  expect(within(view).queryByText(/counterpoint/i)).toBeNull();
  expect(within(view).queryByText(/same point/i)).toBeNull();
});

it("shows the updating banner above the previous details", async () => {
  await visit(({ path }) =>
    path === API_DETAIL ? json({ ...engine.perspective, state: "UPDATING" }) : undefined,
  );
  const view = await list();
  expect(within(view).getByText("Updating Perspectives…")).toBeTruthy();
  expect(within(view).getByTestId("perspective-representatives")).toBeTruthy();
});

describe("member pages", () => {
  it("loads the next page, then restarts silently from the first page on generation_changed", async () => {
    let generationChanged = true;
    const { runtime } = await visit(({ path, query }) => {
      if (path !== API_MEMBERS) return undefined;
      if (query.get("cursor") === "page-2") {
        if (generationChanged) {
          generationChanged = false;
          return error(409, "generation_changed");
        }
        return json({ ...members, results: [m34], next_cursor: null });
      }
      return json({ ...members, results: [m31, m32], next_cursor: "page-2" });
    });
    const view = await list();
    await fireEvent.press(await within(view).findByRole("button", { name: "Load more Opinions" }));
    // Restarted at the first page without a cursor, with no message about it.
    await waitFor(() =>
      expect(reads(runtime, API_MEMBERS).map((call) => call.query.get("cursor"))).toEqual([
        null,
        "page-2",
        null,
      ]),
    );
    const more = await within(view).findByRole("button", { name: "Load more Opinions" });
    expect(within(view).queryByRole("alert")).toBeNull();
    expect(within(view).queryByText(/updated|reload|expired/i)).toBeNull();
    await fireEvent.press(more);
    expect(await within(view).findByTestId("opinion-34")).toBeTruthy();
    expect(reads(runtime, API_DETAIL)).toHaveLength(1);
  });

  it("offers a retry when a later page fails", async () => {
    let failed = false;
    await visit(({ path, query }) => {
      if (path !== API_MEMBERS) return undefined;
      if (query.get("cursor") === "page-2") {
        if (!failed) {
          failed = true;
          return error(503, "server_error");
        }
        return json({ ...members, results: [m34], next_cursor: null });
      }
      return json({ ...members, results: [m31], next_cursor: "page-2" });
    });
    const view = await list();
    await fireEvent.press(await within(view).findByRole("button", { name: "Load more Opinions" }));
    await fireEvent.press(
      await within(view).findByRole("button", { name: "Retry more Opinions" }, { timeout: 10_000 }),
    );
    expect(await within(view).findByTestId("opinion-34")).toBeTruthy();
  });

  it("asks for a reload when a cursor expires", async () => {
    await visit(({ path, query }) =>
      path === API_MEMBERS
        ? query.get("cursor") === "page-2"
          ? error(400, "invalid_cursor")
          : json({ ...members, results: [m31], next_cursor: "page-2" })
        : undefined,
    );
    const view = await list();
    await fireEvent.press(await within(view).findByRole("button", { name: "Load more Opinions" }));
    expect(
      await within(view).findByText("This list has expired. Reload to see the current Opinions."),
    ).toBeTruthy();
  });

  it("reads no Opinion one by one: one detail read and one member page", async () => {
    const { runtime } = await visit();
    await within(await list()).findByTestId("opinion-34");
    expect(reads(runtime, API_DETAIL)).toHaveLength(1);
    expect(reads(runtime, API_MEMBERS)).toHaveLength(1);
    expect(runtime.productCalls.filter((call) => call.path.startsWith("/api/opinions/"))).toEqual(
      [],
    );
  });
});

describe("changed and missing Perspectives", () => {
  it("explains a changed Perspective and goes back to the Pulse it came from", async () => {
    const { app } = await visit(({ path }) =>
      path === API_DETAIL ? error(404, "perspective_changed") : undefined,
    );
    // Cold link: nothing tells which Story it belonged to, so only Feed is offered.
    expect(
      await screen.findByText("This Perspective changed as new Opinions arrived."),
    ).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Back to the Pulse" })).toBeNull();
    expect(screen.getByRole("button", { name: "Go to Feed" })).toBeTruthy();

    await act(() => router.replace(PULSE));
    await waitFor(() => expect(app.pathname()).toBe(PULSE));
    const row = await screen.findByTestId("perspective-301");
    await fireEvent.press(within(row).getByRole("link", { name: /^Open Perspective/ }));
    await fireEvent.press(await screen.findByRole("button", { name: "Back to the Pulse" }));
    await waitFor(() => expect(app.pathname()).toBe(PULSE));
    expect(screen.getByTestId("pulse-distribution")).toBeTruthy();
  });

  it("shows the changed state when the counterpoint has changed, then returns to the Pulse", async () => {
    const { app } = await visit(
      ({ path }) => (path === API_COUNTER ? error(404, "perspective_changed") : undefined),
      PULSE,
    );
    await fireEvent.press(
      within(await screen.findByTestId("perspective-301")).getByRole("link", {
        name: /^Open Perspective/,
      }),
    );
    await fireEvent.press(within(await list()).getByTestId("perspective-counterpoint"));
    await waitFor(() => expect(app.pathname()).toBe(COUNTER));
    await fireEvent.press(await screen.findByRole("button", { name: "Back to the Pulse" }));
    await waitFor(() => expect(app.pathname()).toBe(PULSE));
  });

  it("shows the changed state when the member list answers perspective_changed", async () => {
    await visit(({ path }) =>
      path === API_MEMBERS ? error(404, "perspective_changed") : undefined,
    );
    expect(
      await screen.findByText("This Perspective changed as new Opinions arrived."),
    ).toBeTruthy();
    expect(screen.queryByTestId("perspective-301-list")).toBeNull();
  });

  it("drops the earlier details when a refresh finds the Perspective changed", async () => {
    let attempt = 0;
    await visit(({ path }) =>
      path === API_DETAIL
        ? ++attempt === 1
          ? json(engine.perspective)
          : error(404, "perspective_changed")
        : undefined,
    );
    await list();
    await act(async () => {
      await fireEvent(refreshControl(), "refresh");
    });
    expect(
      await screen.findByText("This Perspective changed as new Opinions arrived."),
    ).toBeTruthy();
    expect(screen.queryByTestId("perspective-representatives")).toBeNull();
    expect(screen.getByRole("button", { name: "Back to the Pulse" })).toBeTruthy();
  });

  it("shows not found for an unknown Perspective", async () => {
    await visit(({ path }) =>
      path === API_DETAIL ? error(404, "perspective_not_found") : undefined,
    );
    expect(await screen.findByText("Perspective not found")).toBeTruthy();
    expect(screen.getByText("This Perspective does not exist.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Go to Feed" })).toBeTruthy();
  });

  it("shows the Story unavailable screen for an archived Story", async () => {
    await visit(({ path }) => (path === API_DETAIL ? error(410, "story_unavailable") : undefined));
    expect(await screen.findByText("Story unavailable")).toBeTruthy();
    expect(screen.queryByTestId("perspective-301-list")).toBeNull();
  });

  it("shows loading, then an error with retry, then the Perspective", async () => {
    const first = deferred<Response>();
    let attempt = 0;
    await visit(({ path }) =>
      path === API_DETAIL
        ? ++attempt === 1
          ? first.promise
          : json(engine.perspective)
        : undefined,
    );
    expect(await screen.findByText("Loading this Perspective")).toBeTruthy();
    await act(() => first.resolve(error(400, "bad_request")));
    expect(await screen.findByText("This Perspective is unavailable right now")).toBeTruthy();
    await fireEvent.press(screen.getByRole("button", { name: "Try again" }));
    expect(await list()).toBeTruthy();
  });

  it("keeps the earlier details when a refresh fails", async () => {
    let attempt = 0;
    await visit(({ path }) =>
      path === API_DETAIL
        ? ++attempt === 1
          ? json(engine.perspective)
          : error(400, "bad_request")
        : undefined,
    );
    await list();
    await act(async () => {
      await fireEvent(refreshControl(), "refresh");
    });
    expect(
      await screen.findByText(
        "Could not refresh this Perspective. The earlier details are still shown.",
      ),
    ).toBeTruthy();
    expect(screen.getByTestId("perspective-representatives")).toBeTruthy();
  });

  it("rejects an invalid Perspective link", async () => {
    await visit(undefined, "/perspectives/abc");
    expect(await screen.findByText("This Perspective link is not valid.")).toBeTruthy();
  });
});

describe("Phase 4 interactions on representatives", () => {
  const markPath = "/api/opinions/32/represents-me";

  it("marks a representative and updates the same Opinion in the member list", async () => {
    const { runtime } = await visit(({ path, method }) =>
      path === markPath && method === "PUT"
        ? json({ opinion_id: "32", represents_me: true, represents_count: 2 })
        : undefined,
    );
    const view = await list();
    await within(view).findByTestId("opinion-34");
    const representative = within(
      within(view).getByTestId("perspective-representatives"),
    ).getByTestId("opinion-32");
    const button = within(representative).getByRole("button", { name: "Represents me" });
    await fireEvent.press(button);
    await waitFor(() => expect(button).toBeSelected());
    expect(within(representative).getByText("2 say this represents them")).toBeTruthy();
    expect(within(view).getAllByText("2 say this represents them")).toHaveLength(2);
    expect(memberRow(runtime, "32")).toMatchObject({
      represents_count: 2,
      viewer: { represents_me: true },
    });
    expect(reads(runtime, markPath).map((call) => call.method)).toEqual(["PUT"]);
  });

  it("disables the mark on the viewer's own representative", async () => {
    await visit();
    const representative = within(
      within(await list()).getByTestId("perspective-representatives"),
    ).getByTestId("opinion-31");
    expect(within(representative).getByRole("button", { name: "Represents me" })).toBeDisabled();
    expect(within(representative).getByText("Your own Opinion")).toBeTruthy();
  });

  it("reports a representative privately, and the member row shows it as reported", async () => {
    const reportPath = "/api/opinions/32/report";
    const { runtime } = await visit(({ path, body }) =>
      path === reportPath
        ? json({
            target: { kind: "opinion", id: "32" },
            reported: true,
            reason: (body as { reason: string }).reason,
          })
        : undefined,
    );
    const view = await list();
    await within(view).findByTestId("opinion-34");
    const representative = within(
      within(view).getByTestId("perspective-representatives"),
    ).getByTestId("opinion-32");
    await fireEvent.press(within(representative).getByRole("button", { name: "Opinion options" }));
    await fireEvent.press(await within(representative).findByRole("button", { name: "Report" }));
    await fireEvent.press(screen.getByRole("radio", { name: "Harassment" }));
    await fireEvent.press(screen.getByRole("button", { name: "Send report" }));
    expect(await screen.findByText("Thanks. Pulso's team will review it.")).toBeTruthy();
    expect(reads(runtime, reportPath).map((call) => call.body)).toEqual([{ reason: "HARASSMENT" }]);
    const detail = runtime.queryClient.getQueryData<{ representatives: { id: string }[] }>(
      queryKeys.perspective("1", "301"),
    );
    expect(detail?.representatives.find((row) => row.id === "32")).toMatchObject({
      viewer: { reported: true },
    });
    expect(memberRow(runtime, "32")).toMatchObject({ viewer: { reported: true } });
  });
});

it("route builder carries only the Perspective ID", () => {
  expect(perspectiveHref("301")).toBe(DETAIL);
  expect(() => perspectiveHref("0301")).toThrow(TypeError);
});
