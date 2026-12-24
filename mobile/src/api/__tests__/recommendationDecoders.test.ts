import { createMobileApi } from "../client";
import {
  decodeDismissalResult,
  decodeFeedPage,
  decodeForYouPage,
  decodeReadingEventsResponse,
  decodeRecommendationPreferences,
} from "../decoders";
import { ApiError, DecodeError } from "../errors";
import { createTransport, type Transport, type TransportRequest } from "../transport";
import { INTEREST_AREAS, type ReadingEvent } from "../types";

import { classifyRecommendationFailure } from "@/features/recommendation/failures";
import { readRetry } from "@/server-state/query";
import { recommendationFixtures as f } from "@/test-utils/recommendationFixtures";

type Json = Record<string, any>;

/** A deep copy of `fixture` with `edit` applied, so a mutation never leaks into another test. */
function mutated(fixture: unknown, edit: (copy: Json) => void): Json {
  const copy = JSON.parse(JSON.stringify(fixture));
  edit(copy);
  return copy;
}

it("decodes every Recommendation success fixture without changing its fields", () => {
  for (const fixture of [f.forYou, f.forYouOther, f.forYouNoSignals, f.forYouLastPage]) {
    expect(decodeForYouPage(fixture)).toEqual(fixture);
  }
  for (const fixture of [f.preferences.response, f.preferencesDefault, f.preferencesPaused]) {
    expect(decodeRecommendationPreferences(fixture)).toEqual(fixture);
  }
  expect(decodeDismissalResult(f.dismissal)).toEqual(f.dismissal);
  expect(decodeReadingEventsResponse(f.readingEvents.response)).toEqual(f.readingEvents.response);
});

it("knows the areas of the contract in their fixed order", () => {
  expect(f.preferencesDefault.available_areas).toEqual(INTEREST_AREAS);
});

const forYou = (edit: (copy: Json) => void) => () => decodeForYouPage(mutated(f.forYou, edit));
const preferences = (edit: (copy: Json) => void) => () =>
  decodeRecommendationPreferences(mutated(f.preferences.response, edit));

it.each([
  // Unknown values
  ["for_you.ordering", forYou((d) => (d.ordering = "for_you_v2"))],
  ["for_you.ordering", forYou((d) => (d.ordering = "story_created_desc_v1"))],
  [
    "for_you.results[0].recommendation.reason",
    forYou((d) => (d.results[0].recommendation.reason = "TRENDING")),
  ],
  [
    "for_you.results[0].recommendation.area",
    forYou((d) => (d.results[0].recommendation.area = "GOSSIP")),
  ],
  ["preferences.state", preferences((d) => (d.state = "OFF"))],
  ["preferences.areas[0]", preferences((d) => (d.areas[0] = "GOSSIP"))],
  ["preferences.available_areas[7]", preferences((d) => (d.available_areas[7] = "GOSSIP"))],
  // Missing members
  ["for_you.personalized", forYou((d) => delete d.personalized)],
  ["for_you.next_cursor", forYou((d) => delete d.next_cursor)],
  ["for_you.results[1].recommendation", forYou((d) => delete d.results[1].recommendation)],
  [
    "for_you.results[1].recommendation.area",
    forYou((d) => delete d.results[1].recommendation.area),
  ],
  ["for_you.results[2].viewer", forYou((d) => delete d.results[2].viewer)],
  ["preferences.notice_seen", preferences((d) => delete d.notice_seen)],
  ["preferences.available_areas", preferences((d) => delete d.available_areas)],
  // A reason and its area belong together, and only a personalized page has reasons
  [
    "for_you.results[0].recommendation.area",
    forYou((d) => (d.results[0].recommendation.area = null)),
  ],
  [
    "for_you.results[1].recommendation.area",
    forYou((d) => (d.results[1].recommendation.area = "HEALTH")),
  ],
  ["for_you.results[3].recommendation", forYou((d) => (d.results[3].recommendation = null))],
  ["for_you.results[0].recommendation", forYou((d) => (d.personalized = false))],
  // Preferences
  ["preferences.areas", preferences((d) => (d.areas = ["HEALTH", "HEALTH"]))],
  ["preferences.areas", preferences((d) => d.available_areas.splice(4, 1))],
  ["preferences.notice_version", preferences((d) => (d.notice_version = 0))],
  // Other results
  ["dismissal.dismissed", () => decodeDismissalResult({ ...f.dismissal, dismissed: false })],
  ["dismissal.story_id", () => decodeDismissalResult({ ...f.dismissal, story_id: 45 })],
  [
    "reading_events.results[0].outcome",
    () =>
      decodeReadingEventsResponse(
        mutated(f.readingEvents.response, (d) => (d.results[0].outcome = "stored")),
      ),
  ],
])("rejects a mutated fixture at %s", (path, run) => {
  expect(run).toThrow(DecodeError);
  expect(run).toThrow(expect.objectContaining({ path }));
});

it("keeps the Latest decoder closed to the For you ordering", () => {
  expect(() => decodeFeedPage(f.forYou)).toThrow(
    expect.objectContaining({ path: "feed.ordering" }),
  );
});

it.each([
  [409, "notice_required", "notice_required"],
  [409, "personalization_paused", "personalization_paused"],
  [400, "invalid_cursor", "invalid_cursor"],
  [404, "story_not_found", "story_not_found"],
  [410, "story_unavailable", "unavailable"],
  [400, "validation_error", "unavailable"],
  [500, "server_error", "unavailable"],
  [400, "notice_required", "unavailable"],
] as const)("maps HTTP %i %s through the production transport", async (status, code, expected) => {
  const body = f.errors.examples.find(
    (example) => example.status === status && example.body.code === code,
  )?.body ?? { code, detail: "Test." };
  const fetch = jest.fn(async () => new Response(JSON.stringify(body), { status }));
  const api = createMobileApi(createTransport({ baseUrl: "https://api.example.test", fetch }));
  const failure = await api.forYou().catch((error: unknown) => error);

  expect(failure).toMatchObject({ kind: "http", status, code });
  expect(classifyRecommendationFailure(failure)).toBe(expected);
  // The reader has to act on a 4xx: repeating the request cannot help.
  expect(readRetry(0, failure as Error)).toBe(status >= 500);
});

it("treats network, malformed and stale-session failures as non-specific outcomes", () => {
  const classify = (kind: ApiError["kind"]) =>
    classifyRecommendationFailure(new ApiError(kind, "for_you.read"));
  expect(classify("network")).toBe("unavailable");
  expect(classify("malformed_dto")).toBe("unavailable");
  expect(classify("stale_session")).toBe("session_changed");
  expect(classifyRecommendationFailure(new Error("boom"))).toBe("unavailable");
});

it("builds each Recommendation request from the contract", async () => {
  const requests: TransportRequest<unknown>[] = [];
  const transport: Transport = {
    request: async <T>(request: TransportRequest<T>) => {
      requests.push(request as TransportRequest<unknown>);
      return undefined as T;
    },
  };
  const api = createMobileApi(transport);
  const events = f.readingEvents.request.events as ReadingEvent[];

  await api.forYou();
  await api.forYou({ cursor: "v1.a+b/c", limit: 20 });
  await api.recommendationPreferences();
  await api.updateRecommendationPreferences(f.preferences.request as never);
  await api.resetRecommendation();
  await api.dismissStory("45");
  await api.undoDismissal("45");
  await api.reportReadingEvents(events);

  expect(requests.map(({ method = "GET", path }) => `${method} ${path}`)).toEqual([
    "GET /api/feed/for-you",
    "GET /api/feed/for-you?cursor=v1.a%2Bb%2Fc&limit=20",
    "GET /api/recommendation/preferences",
    "PATCH /api/recommendation/preferences",
    "POST /api/recommendation/reset",
    "PUT /api/recommendation/dismissals/45",
    "DELETE /api/recommendation/dismissals/45",
    "POST /api/reading-events",
  ]);
  expect(JSON.parse(JSON.stringify(requests[3].body))).toEqual(f.preferences.request);
  expect(requests[4].body).toBeUndefined();
  expect(requests[7].body).toEqual(f.readingEvents.request);
  expect(() => api.dismissStory("045")).toThrow(TypeError);
  expect(() => api.undoDismissal("../reset")).toThrow(TypeError);
});

it("sends only the preference fields that were given, and nothing unknown", async () => {
  const fetch = jest.fn(
    async (_url: unknown, _init?: RequestInit) =>
      new Response(JSON.stringify(f.preferencesPaused), { status: 200 }),
  );
  const api = createMobileApi(
    createTransport({ baseUrl: "https://api.example.test", fetch: fetch as never }),
  );
  const update = { state: "PAUSED" as const, user_id: "7" };
  await expect(api.updateRecommendationPreferences(update)).resolves.toEqual(f.preferencesPaused);
  expect(fetch.mock.calls[0][1]?.body).toBe('{"state":"PAUSED"}');
});
