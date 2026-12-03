import type { Reply } from "@/api/types";
import { opinionCoreFixtures as f } from "@/test-utils/opinionFixtures";
import {
  json,
  readingProduct,
  renderReadingApp,
  storedSession,
  type ProductRequest,
} from "@/test-utils/readingApp";

export const THREAD = "/opinions/29";
export const HEADER = `/api${THREAD}`;
export const REPLIES = `${HEADER}/replies`;
export const REPLY = "/api/replies/37";
export const publicReply: Reply = { ...f.replyPage.results[0], state: "PUBLISHED" };
export const ownReply: Reply = { ...publicReply, viewer: { is_author: true, reported: false } };
export const response = (results: Reply[] = [], next_cursor: string | null = null) =>
  json({ results, next_cursor, ordering: "reply_created_asc_v1" });
export const error = (status: number, code: string) =>
  json({ code, detail: "Example error." }, status);

type Handler = (request: ProductRequest) => Response | Promise<Response> | undefined;
export async function visitThread(handler?: Handler, url = THREAD) {
  const runtime = await storedSession(
    "reader",
    (request) => {
      const result = handler?.(request);
      if (result) return result;
      if (request.path === HEADER) return json({ ...f.opinion, reply_count: 0 });
      if (request.path === REPLIES && request.method === "GET") return response();
      return readingProduct(request);
    },
    { reader: "Caio Vale", other: "Other reader" },
  );
  const app = await renderReadingApp(runtime, url);
  return { runtime, app };
}
