import type { RecommendationPreferences } from "@/api/types";
import {
  json,
  readingProduct,
  type ProductHandler,
  type ProductRequest,
} from "@/test-utils/readingApp";
import { recommendationFixtures } from "@/test-utils/recommendationFixtures";

export const PREFERENCES = "/api/recommendation/preferences";
export const RESET = "/api/recommendation/reset";

/** Contract defaults: active, no areas and the notice not seen. */
export const defaults = recommendationFixtures.preferencesDefault as RecommendationPreferences;

/**
 * A scripted server that keeps one account's preferences as #131 documents them.
 * `intercept` may answer a request first, for failures and delays.
 */
export function preferencesServer(initial: Partial<RecommendationPreferences> = {}) {
  const server = {
    state: { ...defaults, ...initial },
    intercept: undefined as
      ((request: ProductRequest) => Response | Promise<Response> | undefined) | undefined,
    product: undefined as unknown as ProductHandler,
  };
  server.product = (request) => {
    const answer = server.intercept?.(request);
    if (answer) return answer;
    if (request.path === RESET) {
      server.state = { ...server.state, areas: [] };
      return json(server.state);
    }
    if (request.path !== PREFERENCES) return readingProduct(request);
    if (request.method === "PATCH") {
      const { notice_version, ...changes } = request.body as Partial<RecommendationPreferences>;
      if (notice_version !== undefined && notice_version !== server.state.notice_version)
        return json({ code: "validation_error", detail: "The request is invalid." }, 400);
      server.state = {
        ...server.state,
        ...changes,
        notice_seen: server.state.notice_seen || notice_version !== undefined,
      };
    }
    return json(server.state);
  };
  return server;
}
