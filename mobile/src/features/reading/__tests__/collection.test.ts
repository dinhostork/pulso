import { ApiError } from "@/api/errors";
import type { FeedImpressionEvent, FeedImpressionResponse, ReadingEvent } from "@/api/types";
import { ImpressionQueue } from "@/features/impressions/queue";
import { createQueryClient, queryKeys } from "@/server-state/query";
import { deferred, type Deferred } from "@/test-utils/stories";

import { ReadingCollection } from "../collection";

jest.mock("expo-crypto", () => ({ randomUUID: jest.fn(() => crypto.randomUUID()) }));

function setup() {
  const sends: { events: ReadingEvent[]; reply: Deferred<FeedImpressionResponse> }[] = [];
  const impressionSends: FeedImpressionEvent[][] = [];
  const queryClient = createQueryClient();
  const impressions = new ImpressionQueue({
    now: Date.now,
    send: (events) => {
      impressionSends.push(events);
      return new Promise(() => {});
    },
  });
  const collection = new ReadingCollection({
    api: {
      reportReadingEvents: (events) => {
        const reply = deferred<FeedImpressionResponse>();
        sends.push({ events, reply });
        return reply.promise;
      },
    },
    queryClient,
    impressions,
    now: Date.now,
  });
  const change = (epoch: number, accountId: string | null) => {
    impressions.onSessionChange({ epoch, accountId });
    collection.onSessionChange({ epoch, accountId });
  };
  change(1, "1");
  collection.tracker.setAppState("active");
  const read = (storyId: string) => {
    const view = collection.tracker.view(storyId, "detail");
    view.setShown(true);
    return view;
  };
  return { collection, impressions, impressionSends, sends, queryClient, change, read };
}

function impression(surface: FeedImpressionEvent["surface"], id: number): FeedImpressionEvent {
  return {
    event_id: `4f4bb18e-b0e0-4e7f-8cf8-${String(id).padStart(12, "0")}`,
    story_id: String(id),
    feed_session_id: "dd42a0ee-0727-4796-bd11-dba56f1c498b",
    position: 0,
    surface,
    policy_version: 1,
    occurred_at: "2026-12-24T10:00:00.000Z",
  };
}

const advance = (ms: number) => jest.advanceTimersByTimeAsync(ms);

beforeEach(() => jest.useFakeTimers({ now: new Date("2026-12-24T10:00:00Z") }));
afterEach(() => jest.useRealTimers());

it("has its own endpoint, bounds and content-free counters", async () => {
  const { collection, impressions, sends, read } = setup();
  read("45").release();
  await advance(0);
  expect(sends[0].events.map(({ kind }) => kind)).toEqual(["STORY_OPENED", "STORY_READ"]);
  sends[0].reply.resolve({
    results: sends[0].events.map(({ event_id }) => ({
      event_id,
      outcome: "accepted",
      code: null,
    })),
  });
  await advance(0);
  expect(collection.queue.diagnostics()).toMatchObject({ queued: 2, acknowledged: 2, requests: 1 });
  expect(JSON.stringify(collection.queue.diagnostics())).not.toMatch(/45|STORY|BUCKET|10S/);
  expect(impressions.diagnostics()).toMatchObject({ queued: 0, requests: 0 });
});

it("withdraws reading events and For you impressions when stopped, but not Latest ones", async () => {
  const { collection, impressions, impressionSends, sends, read } = setup();
  impressions.enqueue(impression("HOME_FEED", 1), 1);
  impressions.enqueue(impression("FOR_YOU_FEED", 2), 1);
  const view = read("45");
  expect(collection.queue.size()).toBe(1);

  collection.stop();
  view.release();
  await advance(60_000);
  expect(sends).toEqual([]);
  expect(collection.queue.diagnostics().dropped.discarded).toBe(1);
  expect(impressionSends[0].map(({ surface }) => surface)).toEqual(["HOME_FEED"]);
  expect(impressions.diagnostics().dropped.discarded).toBe(1);
});

it.each(["personalization_paused", "notice_required"])(
  "stops on %s, never repeats the batch and reads the preferences again",
  async (code) => {
    const { collection, sends, queryClient, read } = setup();
    const key = queryKeys.recommendationPreferences("1");
    queryClient.setQueryData(key, { state: "ACTIVE" });
    read("45");
    collection.queue.flushNow();
    read("46");
    sends[0].reply.reject(new ApiError("http", "x", { status: 409, code }));
    await advance(0);
    expect(queryClient.getQueryState(key)?.isInvalidated).toBe(true);
    await advance(600_000);
    expect(sends).toHaveLength(1);
    expect(collection.queue.size()).toBe(0);
    queryClient.clear();
  },
);

it("keeps the events of an outage and sends exactly the same ones later", async () => {
  const { collection, sends, read } = setup();
  read("45").release();
  sends[0].reply.reject(new ApiError("network", "x"));
  await advance(2000);
  expect(sends[1].events).toEqual(sends[0].events);
  expect(collection.queue.size()).toBe(2);
});

it("never sends the events of one account with the session of another", async () => {
  const { collection, sends, change, read } = setup();
  const view = read("45");
  const opened = view.source("7");
  change(2, null);
  change(3, "2");
  opened();
  view.release();
  await advance(60_000);
  expect(sends).toEqual([]);
  expect(collection.queue.size()).toBe(0);
});
