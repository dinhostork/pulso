import { IDLE_MS } from "../policy";
import { ReadingTimer } from "../timer";

const SECOND = 1000;

/** Reads for `ms` with a touch every 10 seconds, so idling never matters. */
function readFor(ms: number) {
  const timer = new ReadingTimer();
  timer.setRunning(true, 0);
  for (let now = 0; now < ms; now += 10 * SECOND) timer.interact(now);
  return timer.bucket(ms);
}

it.each([
  [0, "UNDER_10S"],
  [9_999, "UNDER_10S"],
  [10_000, "FROM_10_TO_30S"],
  [29_999, "FROM_10_TO_30S"],
  [30_000, "FROM_30_TO_120S"],
  [119_999, "FROM_30_TO_120S"],
  [120_000, "OVER_120S"],
  [3_600_000, "OVER_120S"],
])("puts %i ms in %s", (ms, bucket) => {
  expect(readFor(ms)).toBe(bucket);
});

it("does not count the time away from the Story", () => {
  const timer = new ReadingTimer();
  timer.setRunning(true, 0);
  timer.setRunning(false, 5 * SECOND);
  timer.setRunning(true, 500 * SECOND);
  expect(timer.bucket(504_999)).toBe("UNDER_10S");
  expect(timer.bucket(505 * SECOND)).toBe("FROM_10_TO_30S");
});

it("stops after 60 seconds without interaction and continues at the next one", () => {
  const timer = new ReadingTimer();
  timer.setRunning(true, 0);
  expect(IDLE_MS).toBe(60 * SECOND);
  // An hour with the screen left open is one minute of reading.
  expect(timer.bucket(3600 * SECOND)).toBe("FROM_30_TO_120S");
  timer.interact(3600 * SECOND);
  expect(timer.bucket(3659_999)).toBe("FROM_30_TO_120S");
  expect(timer.bucket(3660 * SECOND)).toBe("OVER_120S");
});

it("treats coming back as an interaction, but ignores touches while away", () => {
  const timer = new ReadingTimer();
  timer.setRunning(true, 0);
  timer.setRunning(false, 1 * SECOND);
  timer.interact(100 * SECOND);
  timer.setRunning(true, 1000 * SECOND);
  expect(timer.bucket(1029 * SECOND)).toBe("FROM_30_TO_120S");
});

it("survives a device clock that moves backwards", () => {
  const timer = new ReadingTimer();
  timer.setRunning(true, 100 * SECOND);
  timer.interact(50 * SECOND);
  expect(timer.bucket(59_999)).toBe("UNDER_10S");
});

it("never exposes the exact time", () => {
  const timer = new ReadingTimer();
  timer.setRunning(true, 0);
  timer.interact(12_345);
  expect(timer.bucket(12_345)).toBe("FROM_10_TO_30S");
  expect(Object.keys(timer)).toEqual([]);
  expect(JSON.stringify(timer)).toBe("{}");
});
