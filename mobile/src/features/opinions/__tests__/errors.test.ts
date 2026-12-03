import { ApiError, type ApiErrorKind } from "@/api/errors";
import { classifyOpinionWriteFailure } from "../errors";

it.each([
  ["network", undefined, undefined, "unconfirmed"],
  ["timeout", undefined, undefined, "unconfirmed"],
  ["aborted", undefined, undefined, "unconfirmed"],
  ["malformed_json", undefined, undefined, "unconfirmed"],
  ["malformed_dto", undefined, undefined, "unconfirmed"],
  ["http", 502, undefined, "unconfirmed"],
  ["http", 429, "rate_limited", "rate_limited"],
  ["http", 410, "story_unavailable", "unavailable"],
  ["http", 404, "opinion_not_found", "not_found"],
  ["http", 403, "forbidden", "forbidden"],
  ["http", 409, "revision_conflict", "conflict:revision_conflict"],
  ["http", 400, "validation_error", "not_applied"],
  ["stale_session", undefined, undefined, "session_changed"],
] as const)(
  "classifies %s/%s without treating ambiguous writes as rejected",
  (kind, status, code, expected) => {
    expect(
      classifyOpinionWriteFailure(
        new ApiError(kind as ApiErrorKind, "opinion.publish", { status, code }),
      ),
    ).toBe(expected);
  },
);
