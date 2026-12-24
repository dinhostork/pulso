import { ApiError } from "@/api/errors";

/** Typed outcomes of a failed Recommendation read or write (#130). */
export type RecommendationFailure =
  | "notice_required"
  | "personalization_paused"
  | "invalid_cursor"
  | "story_not_found"
  | "session_changed"
  | "unavailable";

const SERVER_CODES: Record<string, RecommendationFailure> = {
  "409:notice_required": "notice_required",
  "409:personalization_paused": "personalization_paused",
  "400:invalid_cursor": "invalid_cursor",
  "404:story_not_found": "story_not_found",
};

/** Map an error to a typed result; anything else is a generic, retryable failure. */
export function classifyRecommendationFailure(error: unknown): RecommendationFailure {
  if (!(error instanceof ApiError)) return "unavailable";
  if (error.kind === "stale_session") return "session_changed";
  if (error.kind !== "http") return "unavailable";
  return SERVER_CODES[`${error.status}:${error.code}`] ?? "unavailable";
}
