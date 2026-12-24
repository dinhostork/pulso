/**
 * Reading-event client policy, version 1 (#137). Changing any value changes
 * what an event means and requires a new `READING_POLICY_VERSION`.
 */
export const READING_POLICY_VERSION = 1 as const;

/** Reading time stops this long after the reader last touched the screen. */
export const IDLE_MS = 60_000;
