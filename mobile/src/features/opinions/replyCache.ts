import type { InfiniteData, QueryClient } from "@tanstack/react-query";

import type { Opinion, OpinionPage, Participation, Reply, ReplyPage } from "@/api/types";
import { queryKeys } from "@/server-state/query";

export type ReplyWindow = InfiniteData<ReplyPage, string | null>;

/** Keep the cursor API's timestamp/decimal-ID order, even across replayed pages. */
export function compareReplies(a: Reply, b: Reply) {
  const time = Date.parse(a.created_at) - Date.parse(b.created_at);
  if (time) return time;
  const micros = (value: string) =>
    Number((value.match(/\.(\d+)/)?.[1] ?? "").padEnd(6, "0").slice(0, 6));
  return (
    micros(a.created_at) - micros(b.created_at) ||
    a.id.length - b.id.length ||
    (a.id < b.id ? -1 : a.id > b.id ? 1 : 0)
  );
}

export function updateReplyWindow(window: ReplyWindow, reply: Reply | null, id: string) {
  const known = window.pages.some((page) => page.results.some((row) => row.id === id));
  const visible = reply?.state === "PUBLISHED" ? reply : null;
  const complete = window.pages.at(-1)?.next_cursor === null;
  const append = Boolean(visible && !known && complete);
  return {
    ...window,
    pages: window.pages.map((page, index) => {
      const results = page.results.flatMap((row) =>
        row.id !== id ? [row] : visible ? [visible] : [],
      );
      if (append && visible && index === window.pages.length - 1) {
        results.push(visible);
      }
      return { ...page, results };
    }),
  };
}

/** Adopt the server's count, not a guessed increment (replays share the same DTO). */
export function updateParentPages(
  client: QueryClient,
  accountId: string,
  parent: Pick<Opinion, "id" | "story_id">,
  latest: Opinion | null,
) {
  const pages = client.getQueriesData<InfiniteData<OpinionPage>>({
    queryKey: queryKeys.opinionsForStory(accountId, parent.story_id),
  });
  for (const [key, data] of pages) {
    if (!data) continue;
    const filter = key.at(-1);
    client.setQueryData<InfiniteData<OpinionPage>>(key, {
      ...data,
      pages: data.pages.map((page) => ({
        ...page,
        results: page.results.flatMap((opinion) => {
          if (opinion.id !== parent.id) return [opinion];
          const visible =
            latest &&
            (filter === null || (latest.state === "PUBLISHED" && latest.position === filter));
          return visible ? [latest] : [];
        }),
      })),
    });
  }
  const key = queryKeys.participation(accountId, parent.story_id);
  if (latest) {
    client.setQueryData<Participation>(key, (participation) =>
      participation?.opinion?.id !== parent.id
        ? participation
        : {
            ...participation,
            opinion: { ...participation.opinion, reply_count: latest.reply_count },
          },
    );
  }
}

export function isComplete(window: ReplyWindow) {
  return window.pages.at(-1)?.next_cursor === null;
}
