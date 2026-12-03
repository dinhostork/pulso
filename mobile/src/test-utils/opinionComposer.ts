import { opinionCoreFixtures as fixtures } from "@/test-utils/opinionFixtures";
import {
  json,
  readingProduct,
  renderReadingApp,
  storedSession,
  type ProductRequest,
} from "@/test-utils/readingApp";

export const LIST = "/stories/45/opinions";
export const COMPOSE = `${LIST}/compose`;
export const PARTICIPATION = "/api/stories/45/participation";
export const OPINIONS = `/api${LIST}`;
export const OPINION = "/api/opinions/29";
export const DISPLAY_NAME = "/account/display-name";
export const PROFILE = "/api/auth/me";
export const error = (status: number, code: string) =>
  json({ code, detail: "Test error." }, status);

type Handler = (request: ProductRequest) => Response | Promise<Response> | undefined;
export async function visitComposer(
  handler?: Handler,
  displayName: string | null = "Reader",
  url = COMPOSE,
) {
  const runtime = await storedSession(
    "reader",
    (request) => {
      const response = handler?.(request);
      if (response) return response;
      if (request.path === PARTICIPATION) return json(fixtures.participationNone);
      if (request.path === OPINIONS && request.method === "GET")
        return json({ ...fixtures.opinionPage, results: [], next_cursor: null });
      return readingProduct(request);
    },
    { reader: displayName, other: "Other" },
  );
  const app = await renderReadingApp(runtime, url);
  return { app, runtime };
}
