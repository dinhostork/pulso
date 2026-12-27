/**
 * The Phase 6 loop through the mocked HTTP boundary (#142). Every Recommendation
 * payload is `recommendation-loop.json`, which the backend suite
 * `tests/recommendation/test_recommendation_loop.py` produces with the real
 * ranking, controls and HTTP views. Only `fetch` is a fake.
 */
import { router } from "expo-router";
import { act, fireEvent, screen, waitFor, within } from "expo-router/testing-library";

import {
  decodeDismissalResult,
  decodeForYouPage,
  decodeRecommendationPreferences,
} from "@/api/decoders";
import type { RecommendationPreferences } from "@/api/types";
import {
  DISMISSED_TEXT,
  NO_SIGNALS_TEXT,
  PAUSED_TEXT,
  reasonText,
} from "@/features/recommendation/copy";
import { refreshControl } from "@/test-utils/hostNodes";
import {
  json,
  renderReadingApp,
  testSession,
  TEST_USERS,
  type ProductHandler,
} from "@/test-utils/readingApp";

import loop from "../../../../docs/contracts/recommendation/recommendation-loop.json";

jest.mock("expo-crypto", () => ({
  randomUUID: () => jest.requireActual("node:crypto").randomUUID(),
}));

const { first_use, reader, other } = loop;
const PREFERENCES = "/api/recommendation/preferences";
const FOR_YOU = "/api/feed/for-you";
const DISMISSAL = `/api/recommendation/dismissals/${reader.dismissal.story_id}`;
const latest = {
  ordering: "story_created_desc_v1",
  results: other.pages[0].results.map(({ recommendation: _, ...card }) => card),
  next_cursor: null,
};

/** Answers each account with what the server answered it at that point of the loop. */
function loopServer() {
  const state = {
    reader: { preferences: first_use as object, pages: reader.pages as object[] },
    other: { preferences: first_use as object, pages: other.pages as object[] },
  };
  const handler: ProductHandler = ({ path, method, body, query, user }) => {
    const account = state[user as "reader" | "other"];
    if (path === PREFERENCES) {
      if (method === "PATCH") {
        const change = body as Partial<RecommendationPreferences>;
        if (user === "other") account.preferences = other.preferences;
        else if (change.state === "PAUSED") account.preferences = reader.paused;
        // The fixture sets the areas and the notice in one request, the app in two.
        else if (change.areas || change.state) account.preferences = reader.preferences;
        else account.preferences = { ...first_use, notice_seen: true };
      }
      return json(account.preferences);
    }
    if (path === "/api/recommendation/reset") {
      state.reader = {
        preferences: reader.after_reset.preferences,
        pages: [reader.after_reset.page],
      };
      return json(state.reader.preferences);
    }
    if (path === FOR_YOU) {
      const cursor = query.get("cursor");
      const [first, next] = account.pages;
      if (cursor === null) return json(first);
      expect(cursor).toBe((first as { next_cursor: string }).next_cursor);
      return json(next);
    }
    if (path === DISMISSAL) {
      account.pages = [reader.after_dismissal];
      return json(reader.dismissal);
    }
    if (path === "/api/feed") return json(latest);
    return json({ code: "not_found", detail: "Not found." }, 404);
  };
  return handler;
}

const press = async (name: string) => fireEvent.press(await screen.findByRole("button", { name }));

async function signIn(username: string) {
  await fireEvent.changeText(await screen.findByLabelText("Username"), username);
  await fireEvent.changeText(screen.getByLabelText("Password"), TEST_USERS[username].password);
  await press("Sign in");
}

/** The order on screen; the list renders at least its first cards. */
const shown = () =>
  screen.getAllByTestId(/^for-you-card-/).map((card) => String(card.props.testID).slice(13));
const expectOrder = async (page: { results: { id: string }[] }) => {
  const ids = page.results.map((card) => card.id);
  await screen.findByTestId(`for-you-card-${ids[0]}`);
  expect(shown().slice(0, ids.length)).toEqual(ids);
};

it("decodes every server response unchanged", () => {
  const pages = [...reader.pages, reader.after_dismissal, reader.after_reset.page, ...other.pages];
  for (const page of pages) expect(decodeForYouPage(page)).toEqual(page);
  for (const preferences of [
    first_use,
    reader.preferences,
    reader.paused,
    reader.after_reset.preferences,
    other.preferences,
  ])
    expect(decodeRecommendationPreferences(preferences)).toEqual(preferences);
  expect(decodeDismissalResult(reader.dismissal)).toEqual(reader.dismissal);
});

it("goes from the notice to an order of one's own, controls it, and starts over for another account", async () => {
  const runtime = testSession(undefined, loopServer());
  const requests = (path: string) => runtime.productCalls.filter((call) => call.path === path);
  const app = await renderReadingApp(runtime);
  await signIn("reader");

  // First use: the notice, then the areas. Nothing personal is requested before it.
  await waitFor(() => expect(app.pathname()).toBe("/personalization/notice"));
  expect(requests(FOR_YOU)).toHaveLength(0);
  await press("Continue");
  for (const area of ["Technology", "Health"])
    await fireEvent.press(await screen.findByRole("checkbox", { name: area }));
  await press("Continue");

  // The server's order, one reason on each card, and the rest of the chain.
  const [first, second] = reader.pages;
  await expectOrder(first);
  for (const { id, title, recommendation } of first.results) {
    const card = within(screen.getByTestId(`for-you-card-${id}`));
    expect(card.getAllByText(title).length).toBeGreaterThan(0);
    expect(
      card.getByText(reasonText(recommendation as Parameters<typeof reasonText>[0])),
    ).toBeTruthy();
  }
  await fireEvent(screen.getByTestId("for-you-list"), "endReached", { distanceFromEnd: 0 });
  await screen.findByTestId(`for-you-card-${second.results[0].id}`);

  // "Not interested" hides the card at once; the next order leaves the Story out.
  const hidden = reader.dismissal.story_id;
  await fireEvent.press(screen.getByTestId(`for-you-dismiss-${hidden}`));
  expect(await screen.findByText(DISMISSED_TEXT)).toBeTruthy();
  await waitFor(() => expect(requests(DISMISSAL).map((call) => call.method)).toEqual(["PUT"]));
  await waitFor(() => expect(screen.getByTestId(`for-you-undo-${hidden}`)).not.toBeBusy());
  await fireEvent(refreshControl(), "refresh");
  await waitFor(() => expect(requests(FOR_YOU)).toHaveLength(3));
  await expectOrder(reader.after_dismissal);

  // Pause shows Latest and says so; Resume brings For you back.
  await press("Personalization");
  await press("Pause personalization");
  await screen.findByRole("button", { name: "Resume personalization" });
  await act(() => router.back());
  expect(await screen.findByText(PAUSED_TEXT)).toBeTruthy();
  expect(await screen.findByTestId(`story-card-${latest.results[0].id}`)).toBeTruthy();
  expect(screen.queryByTestId("for-you-list")).toBeNull();
  await press("Resume");
  await expectOrder(reader.after_dismissal);

  // Reset asks first, then leaves Latest order, no reasons and an invitation.
  await press("Personalization");
  await press("Reset recommendations");
  await press("Reset now");
  expect(await screen.findByText("Your recommendations were reset.")).toBeTruthy();
  await waitFor(() =>
    expect(screen.getByTestId("chosen-areas")).toHaveTextContent("No areas chosen."),
  );
  await act(() => router.back());
  await expectOrder(reader.after_reset.page);
  expect(screen.getByText(NO_SIGNALS_TEXT)).toBeTruthy();
  expect(screen.queryAllByTestId(/^for-you-reason-/)).toEqual([]);
  expect(requests(PREFERENCES).flatMap(({ body }) => (body ? [body] : []))).toEqual([
    { notice_version: 1 },
    { areas: ["TECHNOLOGY", "HEALTH"] },
    { state: "PAUSED" },
    { state: "ACTIVE" },
  ]);

  // Another account on this device answers the notice itself and skips the areas.
  await press("Sign out");
  await signIn("other");
  await waitFor(() => expect(app.pathname()).toBe("/personalization/notice"));
  await press("Continue");
  await press("Skip");
  await expectOrder(other.pages[0]);
  expect(screen.queryAllByTestId(/^for-you-reason-/)).toEqual([]);
  expect(screen.queryByText(DISMISSED_TEXT)).toBeNull();
});
