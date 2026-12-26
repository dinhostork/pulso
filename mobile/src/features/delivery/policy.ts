/**
 * Delivery bounds shared by FeedImpressions (#51) and reading events (#137).
 *
 * Delivery: bounded, in memory only, and best effort. The batch bound equals
 * the server's 1–20 event limit (#43), and a maximal batch is about 5 KiB of
 * the server's 32 KiB body limit. One flush per 5 s is at most 12 requests a
 * minute, a fifth of the server's advisory 60/min throttle, leaving room for
 * leave/background flushes and retries. The 10-minute TTL keeps every retried
 * or Retry-After-delayed event far inside the server's 24-hour occurrence
 * window. Three retries (2 s, 4 s, 8 s backoff) ride out brief outages without
 * outliving the TTL. A full queue is five batches of small fixed-shape events,
 * so memory stays bounded and a backlog drains in five requests.
 */
export const DELIVERY_POLICY = {
  /** Queued events, including those in flight; later events overflow. */
  maxQueued: 100,
  /** Events per request; equals the server's maximum batch. */
  batchSize: 20,
  /** Age after which an undelivered event is dropped. */
  ttlMs: 10 * 60 * 1000,
  /** A partial batch is sent this long after its oldest event was queued. */
  flushIntervalMs: 5000,
  /** Retries after the first attempt for network, timeout, 401 and 5xx failures. */
  maxRetries: 3,
  /** Backoff before retry n (1-based): base × 2^(n-1). */
  retryBaseMs: 2000,
  /** Wait after a 429 without a usable Retry-After header. */
  defaultRetryAfterMs: 30_000,
} as const;

export type DeliveryPolicy = { [K in keyof typeof DELIVERY_POLICY]: number };
