import type { QueryClient } from "@tanstack/react-query";

import type { MobileApi } from "@/api/client";
import type { ReadingEvent } from "@/api/types";
import { DeliveryQueue } from "@/features/delivery/queue";
import type { ImpressionQueue } from "@/features/impressions/queue";
import { classifyRecommendationFailure } from "@/features/recommendation/failures";
import { queryKeys } from "@/server-state/query";
import type { SessionChange } from "@/session/types";

import { ReadingTracker } from "./tracker";

/**
 * Everything the app collects for For you, and the one place that stops it. The
 * reading events have their own queue and counters; the For you impressions
 * travel in the impression queue, so stopping withdraws them from there.
 */
export class ReadingCollection {
  readonly queue: DeliveryQueue<ReadingEvent>;
  readonly tracker: ReadingTracker;
  private accountId: string | null = null;

  constructor(
    private readonly deps: {
      api: Pick<MobileApi, "reportReadingEvents">;
      queryClient: QueryClient;
      impressions: ImpressionQueue;
      now: () => number;
    },
  ) {
    this.queue = new DeliveryQueue<ReadingEvent>({
      now: deps.now,
      send: async (events, signal) => {
        try {
          return await deps.api.reportReadingEvents(events, signal);
        } catch (error) {
          this.onFailure(error);
          throw error;
        }
      },
    });
    this.tracker = new ReadingTracker({ queue: this.queue, now: deps.now });
  }

  onSessionChange(change: SessionChange): void {
    this.tracker.discard();
    this.queue.onSessionChange(change);
    this.accountId = change.accountId;
  }

  /** After a pause, a reset or any other confirmed change of preferences. */
  stop(): void {
    this.tracker.discard();
    this.queue.clear();
    this.deps.impressions.discard((event) => event.surface === "FOR_YOU_FEED");
  }

  /** The reader paused elsewhere, or a new notice is required: the app's copy is out of date. */
  private onFailure(error: unknown): void {
    const failure = classifyRecommendationFailure(error);
    if (failure !== "personalization_paused" && failure !== "notice_required") return;
    if (this.accountId === null) return;
    this.stop();
    void this.deps.queryClient.invalidateQueries({
      queryKey: queryKeys.recommendationPreferences(this.accountId),
    });
  }
}
