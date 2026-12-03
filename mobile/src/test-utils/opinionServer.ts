/** A fixture-backed, account-aware Opinion Core fake for feature tests. */
import { decodeOpinion, decodeOpinionPage, decodeReplyPage } from "@/api/decoders";
import type { Opinion, PositionValue, PublishedOpinion, Reply } from "@/api/types";

import { opinionCoreFixtures as f } from "./opinionFixtures";
import { json, type ProductHandler } from "./readingApp";

export function opinionServer(
  fallback: ProductHandler = () => error(404, "not_found"),
): ProductHandler {
  const opinions = new Map(decodeOpinionPage(f.opinionPage).results.map((row) => [row.id, row]));
  const replies = new Map(decodeReplyPage(f.replyPage).results.map((row) => [row.id, row]));
  const owners = new Map<string, string>();
  const replyOwners = new Map<string, string>();
  const marks = new Map<string, Map<string, number>>();
  const reports = new Set<string>();
  const replay = new Map<string, string>();
  const displayNames = new Map<string, string>();
  let seq = 100;
  const date = () => new Date(Date.UTC(2026, 8, 26, 12, 30, seq)).toISOString();
  const visible = (opinionId: string) =>
    [...replies.values()].filter(
      (row) => row.opinion_id === opinionId && row.state === "PUBLISHED",
    );
  const marksFor = (id: string) => {
    if (!marks.has(id)) marks.set(id, new Map());
    return marks.get(id)!;
  };
  const count = (row: Opinion) => (row.represents_count ?? 0) + marksFor(row.id).size;
  const author = (user: string) => ({ display_name: displayNames.get(user) ?? user });

  function opinionFor(row: Opinion, user: string) {
    const canSee = row.state === "PUBLISHED";
    const rev = canSee ? marksFor(row.id).get(user) : undefined;
    return {
      ...row,
      reply_count: visible(row.id).length,
      represents_count: canSee ? count(row) : null,
      viewer: {
        is_author: canSee && owners.get(row.id) === user,
        represents_me: rev !== undefined,
        represents_me_outdated: rev !== undefined && rev !== row.revision,
        reported: canSee && reports.has(`${user}:opinion:${row.id}`),
      },
    };
  }

  function replyFor(row: Reply, user: string): Reply {
    return {
      ...row,
      viewer: {
        is_author: replyOwners.get(row.id) === user,
        reported: reports.has(`${user}:reply:${row.id}`),
      },
    };
  }

  return (req) => {
    const { path, method, query, user } = req;
    if (!user) return error(401, "not_authenticated");
    const body = (req.body ?? {}) as Record<string, unknown>;
    if (path === "/api/auth/me" && method === "PATCH") {
      displayNames.set(user, String(body.display_name));
      return json({
        ...f.me,
        id: user === "reader" ? "1" : "2",
        username: user,
        display_name: displayNames.get(user),
      });
    }

    const byStory = /^\/api\/stories\/([1-9]\d*)\/(opinions|participation)$/.exec(path);
    if (byStory) {
      const [, storyId, kind] = byStory;
      const current = [...opinions.values()].filter((row) => row.story_id === storyId);
      const own = current.find((row) => owners.get(row.id) === user && row.state !== "DELETED");
      if (kind === "participation" && method === "GET") {
        return json(
          own
            ? {
                ...f.participationPublished,
                story_id: storyId,
                position: own.position,
                opinion: opinionFor(own, user),
              }
            : { ...f.participationNone, story_id: storyId },
        );
      }
      if (kind === "opinions" && method === "GET") {
        const position = query.get("position");
        const items = current
          .filter((row) =>
            position
              ? row.state === "PUBLISHED" && row.position === position
              : row.state === "PUBLISHED" || visible(row.id).length > 0,
          )
          .sort((a, b) => Number(b.id) - Number(a.id));
        return json({
          ...f.opinionPage,
          ...paginate(
            items.map((row) => opinionFor(row, user)),
            query,
          ),
        });
      }
      if (kind === "opinions" && method === "POST") {
        const key = `${user}:opinion:${String(body.client_request_id)}`;
        const previousId = replay.get(key);
        if (previousId) {
          const previous = opinions.get(previousId)!;
          return previous.story_id === storyId
            ? json(opinionFor(previous, user))
            : error(409, "idempotency_conflict");
        }
        if (own) return error(409, "opinion_exists");
        const id = String(++seq);
        const seed = decodeOpinion(f.opinion) as PublishedOpinion;
        const row: PublishedOpinion = {
          ...seed,
          id,
          story_id: storyId,
          author: author(user),
          position: body.position as PositionValue,
          body: String(body.body),
          created_at: date(),
          reply_count: 0,
          represents_count: 0,
        };
        opinions.set(id, row);
        owners.set(id, user);
        replay.set(key, id);
        return json(opinionFor(row, user), 201);
      }
    }

    const byOpinion = /^\/api\/opinions\/([1-9]\d*)(?:\/(replies|represents-me|report))?$/.exec(
      path,
    );
    if (byOpinion) {
      const [, id, kind] = byOpinion;
      const row = opinions.get(id);
      if (!row) return error(404, "opinion_not_found");
      if (kind === "replies" && method === "GET")
        return json({
          ...f.replyPage,
          ...paginate(
            visible(id).map((reply) => replyFor(reply, user)),
            query,
          ),
        });
      if (kind === "replies" && method === "POST") {
        if (row.state !== "PUBLISHED") return error(409, "opinion_not_open");
        const key = `${user}:reply:${String(body.client_request_id)}`;
        const previous = replay.get(key);
        if (previous) {
          const item = replies.get(previous)!;
          return item.opinion_id === id
            ? json(replyFor(item, user))
            : error(409, "idempotency_conflict");
        }
        const replyId = String(++seq);
        const reply: Reply = {
          ...f.replyPage.results[0],
          state: "PUBLISHED",
          id: replyId,
          opinion_id: id,
          body: String(body.body),
          author: author(user),
          created_at: date(),
        };
        replies.set(replyId, reply);
        replyOwners.set(replyId, user);
        replay.set(key, replyId);
        return json(replyFor(reply, user), 201);
      }
      if (kind === "represents-me" && (method === "PUT" || method === "DELETE")) {
        if (method === "PUT") {
          if (row.state !== "PUBLISHED") return error(409, "opinion_not_open");
          if (owners.get(id) === user) return error(409, "own_opinion");
          if (!marksFor(id).has(user)) marksFor(id).set(user, row.revision);
        } else {
          marksFor(id).delete(user);
        }
        return json({
          ...f.representsMe,
          opinion_id: id,
          represents_me: method === "PUT",
          represents_count: count(row),
        });
      }
      if (kind === "report" && method === "PUT") {
        if (owners.get(id) === user) return error(409, "own_content");
        if (row.state !== "PUBLISHED") return error(409, "content_not_open");
        reports.add(`${user}:opinion:${id}`);
        return json({ ...f.report, target: { kind: "opinion", id }, reason: body.reason });
      }
      if (!kind && method === "GET")
        return row.state === "PUBLISHED" || visible(id).length
          ? json(opinionFor(row, user))
          : error(404, "opinion_not_found");
      if (!kind && (method === "PATCH" || method === "DELETE")) {
        if (owners.get(id) !== user) return error(403, "forbidden");
        if (method === "DELETE") {
          opinions.set(id, {
            ...row,
            state: "DELETED",
            author: null,
            body: null,
            position: null,
            revision: null,
            represents_count: null,
          });
          marksFor(id).clear();
          return new Response(null, { status: 204 });
        }
        if (row.state !== "PUBLISHED") return error(409, "opinion_not_open");
        if (row.body === body.body && row.position === body.position)
          return json(opinionFor(row, user));
        if (body.expected_revision !== row.revision) return error(409, "revision_conflict");
        const updated = {
          ...row,
          body: String(body.body),
          position: body.position as PositionValue,
          revision: row.revision + 1,
          edited_at: date(),
        };
        opinions.set(id, updated);
        return json(opinionFor(updated, user));
      }
    }

    const byReply = /^\/api\/replies\/([1-9]\d*)(?:\/(report))?$/.exec(path);
    if (byReply) {
      const [, id, kind] = byReply;
      const reply = replies.get(id);
      if (!reply) return error(404, "reply_not_found");
      const own = replyOwners.get(id) === user;
      if (kind === "report" && method === "PUT") {
        if (own) return error(409, "own_content");
        if (reply.state !== "PUBLISHED") return error(409, "content_not_open");
        reports.add(`${user}:reply:${id}`);
        return json({ ...f.report, target: { kind: "reply", id }, reason: body.reason });
      }
      if (!own) return error(403, "forbidden");
      if (method === "DELETE") {
        replies.set(id, { ...reply, state: "DELETED", body: "" });
        return new Response(null, { status: 204 });
      }
      if (method === "PATCH") {
        if (reply.state !== "PUBLISHED") return error(409, "reply_not_open");
        if (reply.body === body.body) return json(replyFor(reply, user));
        if (body.expected_revision !== reply.revision) return error(409, "revision_conflict");
        const changed = {
          ...reply,
          body: String(body.body),
          revision: reply.revision + 1,
          edited_at: date(),
        };
        replies.set(id, changed);
        return json(replyFor(changed, user));
      }
    }
    return fallback(req);
  };
}

function error(status: number, code: string) {
  return json({ code, detail: "Opinion test server rejected the request." }, status);
}

function paginate<T>(rows: T[], query: URLSearchParams) {
  const start = Number(query.get("cursor")?.replace(/^c/, "") ?? 0);
  const limit = Number(query.get("limit") ?? 20);
  return {
    results: rows.slice(start, start + limit),
    next_cursor: start + limit < rows.length ? `c${start + limit}` : null,
  };
}
