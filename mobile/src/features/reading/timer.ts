import type { ReadingDurationBucket } from "@/api/types";

import { IDLE_MS } from "./policy";

/** The lower bound of each range, longest first; exactly reaching it is inside. */
const BUCKETS: [number, ReadingDurationBucket][] = [
  [120_000, "OVER_120S"],
  [30_000, "FROM_30_TO_120S"],
  [10_000, "FROM_10_TO_30S"],
  [0, "UNDER_10S"],
];

/**
 * Counts the reading time of one session. The count is private to this module:
 * the only thing anyone can ask for is its range. Callers pass the current time,
 * so it has no clock or timer of its own.
 */
export class ReadingTimer {
  #counted = 0;
  /** From when to count, or null while the reader is not on the Story. */
  #since: number | null = null;
  #lastInteraction = 0;

  /** Coming back to the Story counts as an interaction. */
  setRunning(running: boolean, now: number): void {
    if (running === (this.#since !== null)) return;
    this.#settle(now);
    this.#since = running ? now : null;
    this.#lastInteraction = now;
  }

  interact(now: number): void {
    this.#settle(now);
    this.#lastInteraction = now;
  }

  bucket(now: number): ReadingDurationBucket {
    this.#settle(now);
    return BUCKETS.find(([from]) => this.#counted >= from)![1];
  }

  #settle(now: number): void {
    if (this.#since === null) return;
    const until = Math.min(now, this.#lastInteraction + IDLE_MS);
    this.#counted += Math.max(0, until - this.#since);
    this.#since = now;
  }
}
