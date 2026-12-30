import { router } from "expo-router";
import { act, fireEvent, screen, waitFor, within } from "expo-router/testing-library";

import { storyHref, storyPulseHref } from "@/navigation/routes";
import { hostNodes, refreshControl } from "@/test-utils/hostNodes";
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

jest.mock("expo-crypto", () => ({
  randomUUID: () => jest.requireActual("node:crypto").randomUUID(),
}));

const PULSE = "/stories/45/pulse";
const API_PULSE = `/api${PULSE}`;
const LIST = "/stories/45/opinions";
const error = (status: number, code: string) => json({ code, detail: "Test response." }, status);

type Handler = (request: ProductRequest) => Response | Promise<Response> | undefined;
async function visit(handler?: Handler, initialUrl = PULSE) {
  const runtime = await storedSession(
    "reader",
    (request) => {
      const response = handler?.(request);
      if (response) return response;
      if (request.path === API_PULSE) return json(engine.pulse);
      if (request.path.endsWith("/participation")) return json(f.participationNone);
      if (request.path.endsWith("/opinions"))
        return json({ ordering: "opinion_created_desc_v1", results: [], next_cursor: null });
      return readingProduct(request);
    },
    { reader: "Reader" },
  );
  const app = await renderReadingApp(runtime, initialUrl);
  await waitFor(() => expect(runtime.controller.snapshot().status).toBe("authenticated"));
  return { runtime, app };
}

const pulseReads = (runtime: Awaited<ReturnType<typeof visit>>["runtime"]) =>
  runtime.productCalls.filter((call) => call.path === API_PULSE).length;

describe("navigation", () => {
  it("opens from the Story's Discussion entrance below the facts; back returns to the Story", async () => {
    const { runtime, app } = await visit(undefined, "/");
    await screen.findByRole("header", { name: "Feed" });
    await act(() => router.push(storyHref("45")));
    await screen.findByRole("button", { name: "View current sources" });
    expect(pulseReads(runtime)).toBe(0);
    await fireEvent.press(screen.getByRole("button", { name: "Opinions from Pulso users" }));
    expect(await screen.findByTestId("pulse-distribution")).toBeTruthy();
    expect(app.pathname()).toBe(PULSE);
    await act(() => router.back());
    await waitFor(() => expect(app.pathname()).toBe("/stories/45"));
  });

  it("opens a cold deep link with Feed beneath it", async () => {
    const { app } = await visit();
    await screen.findByTestId("pulse-distribution");
    await act(() => router.back());
    await waitFor(() => expect(app.pathname()).toBe("/"));
    expect(await screen.findByRole("header", { name: "Feed" })).toBeTruthy();
  });

  it("links unassigned Opinions to the Phase 4 list on that position, then back", async () => {
    const { runtime, app } = await visit();
    const oppose = await screen.findByTestId("pulse-position-OPPOSE");
    expect(within(oppose).getByText(/3 Opinions not in a Perspective/)).toBeTruthy();
    await fireEvent.press(
      within(oppose).getByRole("link", { name: "See all Opinions with this position: Oppose" }),
    );
    await waitFor(() => expect(app.pathname()).toBe(LIST));
    expect(await screen.findByRole("tab", { name: "Oppose" })).toBeSelected();
    await waitFor(() =>
      expect(
        runtime.productCalls.some(
          (call) => call.path === `/api${LIST}` && call.query.get("position") === "OPPOSE",
        ),
      ).toBe(true),
    );
    await act(() => router.back());
    await waitFor(() => expect(app.pathname()).toBe(PULSE));
    expect(screen.getByTestId("pulse-distribution")).toBeTruthy();
  });
});

describe("pulse.json", () => {
  it("shows the disclosure, the distribution with percentages and one accessible summary", async () => {
    await visit();
    const distribution = await screen.findByTestId("pulse-distribution");
    expect(
      screen.getByText(
        "Opinions from Pulso users. These figures do not constitute a public opinion poll.",
      ),
    ).toBeTruthy();
    expect(screen.getByTestId("pulse-participants")).toHaveTextContent("23 participants");
    expect(distribution.props.accessibilityLabel).toBe(
      "Support 10, 44 percent; Oppose 7, 30 percent; Partly support 4, 17 percent; Still forming a view 2, 9 percent",
    );
    expect(distribution.props.accessible).toBe(true);
    expect(within(distribution).getByText("10 · 44%")).toBeTruthy();
    expect(screen.queryByText("Percentages appear once 10 people take part.")).toBeNull();
  });

  it("shows each Perspective's system label, size, quote, counterpoint and the viewer's membership", async () => {
    await visit();
    const access = await screen.findByTestId("perspective-301");
    const terms = within(access).getByLabelText(
      "access, rural clinics, waiting times, system label",
    );
    expect(within(terms).getByText("System label · not written by a person")).toBeTruthy();
    expect(within(access).getByText("4 Opinions")).toBeTruthy();
    expect(
      within(access).getByLabelText(
        "Quote from Ana Luz, supports: Rural clinics finally get shorter waiting times, which is the point.",
      ),
    ).toBeTruthy();
    expect(within(access).getByText("Has a counterpoint")).toBeTruthy();
    expect(within(access).getByText("Your Opinion is in this Perspective.")).toBeTruthy();

    const jobs = screen.getByTestId("perspective-302");
    expect(within(jobs).getByText("3 Opinions")).toBeTruthy();
    expect(within(jobs).queryByText("Has a counterpoint")).toBeNull();
    expect(within(jobs).queryByText("Your Opinion is in this Perspective.")).toBeNull();
    expect(screen.getAllByText("Your Opinion is in this Perspective.")).toHaveLength(1);
    expect(screen.queryByText(/\+\d+ more/)).toBeNull();
  });

  it("calls a Perspective without label terms just Perspective", async () => {
    const pulse = structuredClone(engine.pulse);
    for (const group of pulse.perspectives.by_position)
      for (const item of group.items) item.label_terms = [];
    await visit((request) => (request.path === API_PULSE ? json(pulse) : undefined));
    const row = await screen.findByTestId("perspective-301");
    const terms = within(row).getByLabelText("Perspective");
    expect(within(terms).getByText("Perspective")).toBeTruthy();
    expect(within(terms).getByText("System label · not written by a person")).toBeTruthy();
    expect(within(row).getByRole("link", { name: "Open Perspective" })).toBeTruthy();
  });

  it("never shows representation counts, recency, ranking wording or summary-row controls", async () => {
    await visit();
    await screen.findByTestId("perspective-301");
    for (const forbidden of [
      /represents them/i,
      /represents me/i,
      /ago\b/i,
      /just now/i,
      /most relevant/i,
      /newest/i,
      /repl(y|ies)/i,
      /report/i,
    ]) {
      expect(screen.queryByText(forbidden)).toBeNull();
      expect(screen.queryByLabelText(forbidden)).toBeNull();
    }
    expect(screen.queryByRole("button", { name: /Represents me|Report|More options/ })).toBeNull();
  });

  it("labels the composer action from the viewer's participation", async () => {
    await visit();
    expect(await screen.findByRole("button", { name: "Give my Opinion" })).toBeTruthy();
  });

  it("offers to edit a published Opinion", async () => {
    await visit(({ path }) =>
      path.endsWith("/participation") ? json(f.participationPublished) : undefined,
    );
    expect(await screen.findByRole("button", { name: "Edit my Opinion" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Give my Opinion" })).toBeNull();
  });

  it("shows +N more when a position has more Perspectives than listed", async () => {
    const support = engine.pulse.perspectives.by_position[0];
    await visit(({ path }) =>
      path === API_PULSE
        ? json({
            ...engine.pulse,
            perspectives: {
              ...engine.pulse.perspectives,
              by_position: [
                { ...support, more_count: 2 },
                ...engine.pulse.perspectives.by_position.slice(1),
              ],
            },
          })
        : undefined,
    );
    const group = await screen.findByTestId("pulse-position-SUPPORT");
    expect(within(group).getByText("+2 more")).toBeTruthy();
  });
});

it("pulse-small.json shows counts only, with the threshold note", async () => {
  await visit(({ path }) => (path === API_PULSE ? json(engine.pulseSmall) : undefined));
  const distribution = await screen.findByTestId("pulse-distribution");
  expect(distribution.props.accessibilityLabel).toBe(
    "Support 4; Oppose 2; Partly support 1; Still forming a view 0",
  );
  expect(screen.getByText("Percentages appear once 10 people take part.")).toBeTruthy();
  expect(screen.getByTestId("pulse-participants")).toHaveTextContent("7 participants");
  expect(screen.queryByText(/%/)).toBeNull();
  expect(screen.queryByText(/percent/)).toBeNull();
  expect(screen.getByTestId("perspective-301")).toBeTruthy();
  expect(screen.queryByText("Your Opinion is in this Perspective.")).toBeNull();
});

it("pulse-updating.json keeps the previous Perspectives under the updating banner", async () => {
  await visit(({ path }) => (path === API_PULSE ? json(engine.pulseUpdating) : undefined));
  expect(await screen.findByText("Updating Perspectives…")).toBeTruthy();
  expect(screen.getByTestId("perspective-301")).toBeTruthy();
  expect(screen.getByTestId("pulse-participants")).toHaveTextContent("12 participants");
});

it("pulse-empty.json shows zero participants and no Perspectives yet", async () => {
  await visit(({ path }) => (path === API_PULSE ? json(engine.pulseEmpty) : undefined));
  expect(await screen.findByTestId("pulse-participants")).toHaveTextContent("0 participants");
  expect(
    screen.getByText(
      "No Perspectives yet. They appear when at least 3 Opinions make a similar point.",
    ),
  ).toBeTruthy();
  expect(screen.queryByText(/not in a Perspective/)).toBeNull();
  expect(screen.getByRole("button", { name: "Give my Opinion" })).toBeTruthy();
});

describe("failures", () => {
  it("shows loading, then an error with retry, then the Pulse", async () => {
    const first = deferred<Response>();
    let attempt = 0;
    await visit(({ path }) =>
      path === API_PULSE ? (++attempt === 1 ? first.promise : json(engine.pulse)) : undefined,
    );
    expect(await screen.findByText("Loading the Pulse")).toBeTruthy();
    await act(() => first.resolve(error(400, "bad_request")));
    expect(await screen.findByText("The Pulse is unavailable right now")).toBeTruthy();
    await fireEvent.press(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByTestId("pulse-distribution")).toBeTruthy();
  });

  it.each([
    [410, "story_unavailable", "Story unavailable"],
    [404, "story_not_found", "Story not found"],
  ])("shows the Story's %s screen", async (status, code, title) => {
    await visit(({ path }) => (path === API_PULSE ? error(status, code) : undefined));
    expect(await screen.findByText(title)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Go to Feed" })).toBeTruthy();
    expect(screen.queryByTestId("pulse-distribution")).toBeNull();
  });

  it("keeps the earlier figures when a refresh fails", async () => {
    let attempt = 0;
    await visit(({ path }) =>
      path === API_PULSE
        ? ++attempt === 1
          ? json(engine.pulse)
          : error(400, "bad_request")
        : undefined,
    );
    await screen.findByTestId("pulse-distribution");
    await act(async () => {
      await fireEvent(refreshControl(), "refresh");
    });
    expect(
      await screen.findByText("Could not refresh the Pulse. The earlier figures are still shown."),
    ).toBeTruthy();
    expect(screen.getByTestId("perspective-301")).toBeTruthy();
  });

  it("rejects an invalid Story link", async () => {
    await visit(undefined, "/stories/abc/pulse");
    expect(await screen.findByText("This Story link is not valid.")).toBeTruthy();
  });
});

describe("refreshing", () => {
  it("refetches on pull-to-refresh and on refocus, never by polling", async () => {
    jest.useFakeTimers();
    try {
      const { runtime } = await visit();
      await screen.findByTestId("pulse-distribution");
      expect(pulseReads(runtime)).toBe(1);
      await act(async () => {
        await fireEvent(refreshControl(), "refresh");
      });
      await waitFor(() => expect(pulseReads(runtime)).toBe(2));
      await act(async () => {
        jest.advanceTimersByTime(5 * 60_000);
      });
      expect(pulseReads(runtime)).toBe(2);
      await act(() => router.push(storyHref("45")));
      await screen.findByRole("button", { name: "View current sources" });
      await act(() => router.back());
      await waitFor(() => expect(pulseReads(runtime)).toBe(3));
    } finally {
      jest.useRealTimers();
    }
  });

  it("shows the new distribution and UPDATING after the viewer publishes", async () => {
    let published = false;
    const { app } = await visit(({ path, method, body }) => {
      if (path === API_PULSE) return json(published ? engine.pulseUpdating : engine.pulseSmall);
      if (path === `/api${LIST}` && method === "POST") {
        published = true;
        return json(
          { ...f.opinion, ...(body as object), viewer: f.participationPublished.opinion.viewer },
          201,
        );
      }
    });
    await screen.findByText("Percentages appear once 10 people take part.");
    await fireEvent.press(await screen.findByRole("button", { name: "Give my Opinion" }));
    await fireEvent.press(await screen.findByRole("radio", { name: "Support" }));
    await fireEvent.changeText(screen.getByLabelText("Your argument"), "My argument.");
    await fireEvent.press(screen.getByRole("button", { name: "Publish Opinion" }));
    await waitFor(() => expect(app.pathname()).toBe(LIST));
    await act(() => router.back());
    await waitFor(() => expect(app.pathname()).toBe(PULSE));
    expect(await screen.findByText("Updating Perspectives…")).toBeTruthy();
    expect(screen.getByTestId("pulse-distribution").props.accessibilityLabel).toBe(
      "Support 6, 50 percent; Oppose 3, 25 percent; Partly support 2, 17 percent; Still forming a view 1, 8 percent",
    );
    expect(screen.queryByText("Percentages appear once 10 people take part.")).toBeNull();
  });
});

it("wraps labels and never truncates counts at the largest font scale", async () => {
  await visit();
  await screen.findByTestId("perspective-301");
  const scroll = screen.getByTestId("pulse-scroll");
  const texts = hostNodes().filter(
    (node) => node.type === "Text" && within(scroll).queryAllByText(/./).includes(node),
  );
  expect(texts.length).toBeGreaterThan(0);
  for (const node of texts) {
    expect(node.props.numberOfLines).toBeUndefined();
    expect(node.props.adjustsFontSizeToFit).toBeUndefined();
    expect(node.props.allowFontScaling).not.toBe(false);
  }
  const counts = within(screen.getByTestId("pulse-distribution")).getByText("10 · 44%");
  expect(counts.parent?.props.style).toEqual(
    expect.objectContaining({ flexDirection: "row", flexWrap: "wrap" }),
  );
});

it("route builder carries only the Story ID", () => {
  expect(storyPulseHref("45")).toBe(PULSE);
});
