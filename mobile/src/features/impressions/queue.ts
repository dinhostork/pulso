import type { FeedImpressionEvent } from "@/api/types";
import {
  DeliveryQueue,
  type DeliveryDiagnostics,
  type DeliveryQueueDeps,
} from "@/features/delivery/queue";

export type ImpressionQueueDeps = DeliveryQueueDeps<FeedImpressionEvent>;
export type ImpressionDiagnostics = DeliveryDiagnostics;

/** FeedImpression delivery: `POST /api/feed-impressions` through the shared queue. */
export class ImpressionQueue extends DeliveryQueue<FeedImpressionEvent> {}
