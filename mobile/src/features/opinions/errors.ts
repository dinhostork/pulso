import { ApiError } from "@/api/errors";

export type OpinionWriteFailure =
  | "unconfirmed"
  | "not_applied"
  | "rate_limited"
  | "unavailable"
  | "not_found"
  | "forbidden"
  | `conflict:${string}`
  | "session_changed";

/** A gateway or bad success body does not prove that a write was rejected. */
export function classifyOpinionWriteFailure(error: unknown): OpinionWriteFailure {
  if (!(error instanceof ApiError)) return "unconfirmed";
  if (error.kind === "stale_session") return "session_changed";
  if (["network", "timeout", "malformed_json", "malformed_dto", "aborted"].includes(error.kind))
    return "unconfirmed";
  if (error.kind !== "http") return "not_applied";
  if ((error.status ?? 0) >= 500) return "unconfirmed";
  if (error.status === 429) return "rate_limited";
  if (error.status === 410) return "unavailable";
  if (error.status === 404) return "not_found";
  if (error.status === 403) return "forbidden";
  if (error.status === 409) return `conflict:${error.code ?? "unknown"}`;
  return "not_applied";
}
