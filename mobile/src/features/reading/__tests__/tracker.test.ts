import type { ReadingEvent } from "@/api/types";
import { DeliveryQueue } from "@/features/delivery/queue";

import { ReadingTracker } from "../tracker";

jest.mock("expo-crypto", () => ({ randomUUID: jest.fn(() => crypto.randomUUID()) }));

function setup(uuid?: () => string) {
  const queue = new DeliveryQueue<ReadingEvent>({
    now: Date.now,
    send: () => new Promise(() => {}),
  });
  queue.onSessionChange({ epoch: 3, accountId: "1" });
  const events: ReadingEvent[] = [];
  const epochs: number[] = [];
  jest.spyOn(queue, "enqueue").mockImplementation((event, epoch) => {
    events.push(event);
    epochs.push(epoch);
    return true;
  });
  const flush = jest.spyOn(queue, "flushNow");
  const tracker = new ReadingTracker({ queue, uuid });
  tracker.setAppState("active");
  const facts = () =>
    events.map((event) => [event.kind, event.duration_bucket ?? event.article_id].join(" ").trim());
  return { tracker, events, epochs, facts, flush, queue };
}

const advance = (seconds: number) => jest.advanceTimersByTime(seconds * 1000);

beforeEach(() => jest.useFakeTimers({ now: new Date("2026-12-24T10:00:00Z") }));
afterEach(() => jest.useRealTimers());

it("reports one open and one read with the exact contract fields", () => {
  const { tracker, events, epochs, flush } = setup();
  const view = tracker.view("45", "detail");
  view.setShown(true);
  advance(12);
  view.setShown(false);
  view.setShown(true);
  view.setShown(false);
  view.release();
  expect(events).toEqual([
    {
      event_id: expect.any(String),
      kind: "STORY_OPENED",
      story_id: "45",
      reading_session_id: expect.any(String),
      duration_bucket: null,
      article_id: null,
      policy_version: 1,
      occurred_at: "2026-12-24T10:00:00.000Z",
    },
    {
      event_id: expect.any(String),
      kind: "STORY_READ",
      story_id: "45",
      reading_session_id: events[0].reading_session_id,
      duration_bucket: "FROM_10_TO_30S",
      article_id: null,
      policy_version: 1,
      occurred_at: "2026-12-24T10:00:12.000Z",
    },
  ]);
  expect(epochs).toEqual([3, 3]);
  expect(new Set(events.map(({ event_id }) => event_id)).size).toBe(2);
  // Leaving the Story sends at once.
  expect(flush).toHaveBeenCalledTimes(1);
});

it("reports nothing for a screen that never showed its content", () => {
  const { tracker, events } = setup();
  const view = tracker.view("45", "detail");
  advance(60);
  view.setShown(false);
  view.release();
  expect(events).toEqual([]);
});

it("shares one session between the detail and the sources of a Story", () => {
  const { tracker, events, facts } = setup();
  const detail = tracker.view("45", "detail");
  detail.setShown(true);
  advance(6);
  const sources = tracker.view("45", "sources");
  // The new screen may report before the old one loses focus.
  sources.setShown(true);
  detail.setShown(false);
  advance(5);
  sources.setShown(false);
  sources.release();
  detail.setShown(true);
  expect(facts()).toEqual(["STORY_OPENED"]);
  detail.release();
  expect(facts()).toEqual(["STORY_OPENED", "STORY_READ FROM_10_TO_30S"]);
  expect(new Set(events.map(({ reading_session_id }) => reading_session_id)).size).toBe(1);
});

it("does not call the sources alone an opened Story", () => {
  const { tracker, facts } = setup();
  const sources = tracker.view("45", "sources");
  sources.setShown(true);
  advance(40);
  sources.release();
  expect(facts()).toEqual(["STORY_READ FROM_30_TO_120S"]);
});

it("stops the clock while another screen covers the Story", () => {
  const { tracker, facts } = setup();
  const view = tracker.view("45", "detail");
  view.setShown(true);
  advance(5);
  view.setShown(false);
  advance(600);
  view.setShown(true);
  advance(4);
  view.release();
  expect(facts()).toEqual(["STORY_OPENED", "STORY_READ UNDER_10S"]);
});

it("reports each source once, and only after the browser took it", () => {
  const { tracker, facts } = setup();
  const view = tracker.view("45", "detail");
  view.setShown(true);
  const opened = view.source("7");
  expect(facts()).toEqual(["STORY_OPENED"]);
  opened();
  view.source("7")();
  view.source("8")();
  expect(facts()).toEqual(["STORY_OPENED", "SOURCE_OPENED 7", "SOURCE_OPENED 8"]);
});

it("closes the session in the background and starts another on return", () => {
  const { tracker, events, facts, flush } = setup();
  const view = tracker.view("45", "detail");
  view.setShown(true);
  advance(31);
  const opened = view.source("7");
  tracker.setAppState("inactive");
  expect(facts()).toEqual(["STORY_OPENED"]);
  tracker.setAppState("background");
  expect(facts()).toEqual(["STORY_OPENED", "STORY_READ FROM_30_TO_120S"]);
  expect(flush).toHaveBeenCalledTimes(1);

  // The browser confirms after the app left: the event still belongs to that session.
  opened();
  expect(flush).toHaveBeenCalledTimes(2);
  advance(900);
  tracker.setAppState("active");
  advance(3);
  view.release();
  expect(facts().slice(2)).toEqual(["SOURCE_OPENED 7", "STORY_OPENED", "STORY_READ UNDER_10S"]);
  const [first, , source, second] = events;
  expect(source.reading_session_id).toBe(first.reading_session_id);
  expect(second.reading_session_id).not.toBe(first.reading_session_id);
});

it("does not count an inactive app, and keeps the session", () => {
  const { tracker, facts } = setup();
  const view = tracker.view("45", "detail");
  view.setShown(true);
  advance(5);
  tracker.setAppState("inactive");
  advance(50);
  tracker.setAppState("active");
  advance(4);
  view.release();
  expect(facts()).toEqual(["STORY_OPENED", "STORY_READ UNDER_10S"]);
});

it("does not reopen a covered Story when the app returns", () => {
  const { tracker, facts } = setup();
  const view = tracker.view("45", "detail");
  view.setShown(true);
  view.setShown(false);
  tracker.setAppState("background");
  tracker.setAppState("active");
  expect(facts()).toEqual(["STORY_OPENED", "STORY_READ UNDER_10S"]);
  view.release();
  expect(facts()).toHaveLength(2);
});

it("forgets open sessions when collection stops, including a source still opening", () => {
  const { tracker, facts } = setup();
  const view = tracker.view("45", "detail");
  view.setShown(true);
  const opened = view.source("7");
  tracker.discard();
  opened();
  view.setShown(false);
  tracker.setAppState("background");
  tracker.setAppState("active");
  view.release();
  expect(facts()).toEqual(["STORY_OPENED"]);
});

it("keeps the sessions of two Stories apart", () => {
  const { tracker, events } = setup();
  const first = tracker.view("45", "detail");
  first.setShown(true);
  first.setShown(false);
  const second = tracker.view("46", "detail");
  second.setShown(true);
  second.release();
  first.release();
  expect(events.map(({ story_id, kind }) => `${story_id} ${kind}`)).toEqual([
    "45 STORY_OPENED",
    "46 STORY_OPENED",
    "46 STORY_READ",
    "45 STORY_READ",
  ]);
  expect(new Set(events.map(({ reading_session_id }) => reading_session_id)).size).toBe(2);
});

it("produces nothing without a secure generator", () => {
  const { tracker, events } = setup(() => {
    throw new Error("unavailable");
  });
  const view = tracker.view("45", "detail");
  view.setShown(true);
  view.source("7")();
  view.release();
  expect(events).toEqual([]);
});
