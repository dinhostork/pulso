import type { QueryClient } from "@tanstack/react-query";

import { ApiError } from "@/api/errors";
import { queryKeys } from "@/server-state/query";

/** Typed outcomes of a failed Pulse, Perspective or member-page read (#89). */
export type EngineReadFailure =
  | "perspective_not_found"
  | "perspective_changed"
  | "generation_changed"
  | "story_unavailable"
  | "story_not_found"
  | "invalid_cursor"
  | "session_changed"
  | "unavailable";

const SERVER_CODES: Record<string, EngineReadFailure> = {
  "404:perspective_not_found": "perspective_not_found",
  "404:perspective_changed": "perspective_changed",
  "409:generation_changed": "generation_changed",
  "410:story_unavailable": "story_unavailable",
  "404:story_not_found": "story_not_found",
  "400:invalid_cursor": "invalid_cursor",
};

/** Map a read error to a typed result; anything else is a generic, retryable failure. */
export function classifyEngineReadFailure(error: unknown): EngineReadFailure {
  if (!(error instanceof ApiError)) return "unavailable";
  if (error.kind === "stale_session") return "session_changed";
  if (error.kind !== "http") return "unavailable";
  return SERVER_CODES[`${error.status}:${error.code}`] ?? "unavailable";
}

/** Own publish, edit and delete change the Story's Pulse: refetch it when next shown. */
export function invalidateStoryPulse(client: QueryClient, accountId: string, storyId: string) {
  return client.invalidateQueries({ queryKey: queryKeys.pulse(accountId, storyId), exact: true });
}

/**
 * A member cursor from a superseded generation answers 409 `generation_changed`:
 * drop every retained page so the list restarts from the first page.
 */
export function resetMembersOnGenerationChange(
  client: QueryClient,
  accountId: string,
  perspectiveId: string,
  error: unknown,
): Promise<void> | null {
  if (classifyEngineReadFailure(error) !== "generation_changed") return null;
  return client.resetQueries({
    queryKey: queryKeys.perspectiveMembers(accountId, perspectiveId),
    exact: true,
  });
}
