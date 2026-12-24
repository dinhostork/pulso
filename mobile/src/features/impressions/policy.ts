/**
 * FeedImpression client policy, version 1 (ADR-0012, issue #51).
 *
 * Qualification: a HOME_FEED Story card is exposed when at least half of it
 * is visible — measured against the smaller of card and viewport height, so a
 * card taller than the screen (long text, large accessibility type) qualifies
 * by filling the viewport — for one continuous second while the Feed route is
 * focused and the app is in the foreground. This mirrors the common
 * "50% for one continuous second" viewability convention, is long enough that
 * rapid scrolling and fast taps into a Story never qualify, and short enough
 * that a reader who pauses on a card does.
 *
 * Delivery bounds are shared with reading events, see `features/delivery/policy`.
 *
 * Changing any qualification value changes what an event means and requires a
 * new `POLICY_VERSION`; delivery bounds can change without one.
 */
export const POLICY_VERSION = 1 as const;

export const EXPOSURE_POLICY = {
  /** Minimum visible share (0–1) of a card; exactly reaching it qualifies. */
  visibleShare: 0.5,
  /** Continuous milliseconds at or above the share; exactly reaching it qualifies. */
  dwellMs: 1000,
} as const;

export type ExposurePolicy = { visibleShare: number; dwellMs: number };

export { DELIVERY_POLICY, type DeliveryPolicy } from "@/features/delivery/policy";
