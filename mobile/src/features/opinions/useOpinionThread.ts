import { skipToken, useInfiniteQuery, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import { useMobileApi } from "@/api/MobileApiProvider";
import { MAX_RETAINED_PAGES, nextRetainedCursor, queryKeys } from "@/server-state/query";
import { useSession } from "@/session/SessionProvider";

import { compareReplies, type ReplyWindow } from "./replyCache";

const explicit = {
  refetchOnMount: false,
  refetchOnWindowFocus: false,
  refetchOnReconnect: false,
  staleTime: Infinity,
} as const;

export function useOpinionThread(accountId: string, opinionId: string) {
  const api = useMobileApi();
  const client = useQueryClient();
  const { controller } = useSession();
  const headerKey = queryKeys.opinion(accountId, opinionId);
  const repliesKey = queryKeys.replies(accountId, opinionId);
  const dirtyKey = queryKeys.replyWindowDirty(accountId, opinionId);
  const { data: hasUnseen } = useQuery<boolean>({
    queryKey: dirtyKey,
    queryFn: skipToken,
    initialData: false,
  });
  const header = useQuery({
    queryKey: headerKey,
    queryFn: ({ signal }) => api.opinion(opinionId, signal),
    ...explicit,
  });
  const replies = useInfiniteQuery({
    queryKey: repliesKey,
    queryFn: ({ pageParam, signal }) =>
      api.replies(opinionId, { cursor: pageParam ?? undefined, signal }),
    initialPageParam: null as string | null,
    getNextPageParam: nextRetainedCursor,
    ...explicit,
  });
  const [refreshing, setRefreshing] = useState(false);
  const [refreshError, setRefreshError] = useState<unknown>(null);
  const refreshFlight = useRef<AbortController | null>(null);
  const nextFlight = useRef(false);
  useEffect(
    () => () => {
      refreshFlight.current?.abort();
      refreshFlight.current = null;
    },
    [],
  );

  async function refresh() {
    if (
      refreshFlight.current ||
      client.isMutating({ mutationKey: queryKeys.replyWrite(accountId, opinionId), exact: true })
    )
      return false;
    const attempt = new AbortController();
    const epoch = controller.sessionEpoch();
    refreshFlight.current = attempt;
    setRefreshing(true);
    setRefreshError(null);
    const current = () => refreshFlight.current === attempt && controller.sessionEpoch() === epoch;
    try {
      // Fetch from the first page to advance the cursor snapshot. Do not
      // replace existing data if the explicit refresh fails.
      const [opinion, page] = await Promise.all([
        api.opinion(opinionId, attempt.signal),
        api.replies(opinionId, { signal: attempt.signal }),
      ]);
      if (!current()) return false;
      await Promise.all([
        client.cancelQueries({ queryKey: headerKey, exact: true }),
        client.cancelQueries({ queryKey: repliesKey, exact: true }),
      ]);
      if (!current()) return false;
      client.setQueryData(headerKey, opinion);
      client.setQueryData<ReplyWindow>(repliesKey, { pages: [page], pageParams: [null] });
      client.setQueryData(dirtyKey, false);
      return true;
    } catch (error) {
      if (current()) setRefreshError(error);
      return false;
    } finally {
      if (current()) {
        refreshFlight.current = null;
        setRefreshing(false);
      }
    }
  }

  function loadMore() {
    if (nextFlight.current || refreshFlight.current || replies.isFetching || !replies.hasNextPage)
      return;
    nextFlight.current = true;
    void replies.fetchNextPage({ cancelRefetch: false }).finally(() => {
      nextFlight.current = false;
    });
  }

  const pages = replies.data?.pages ?? [];
  const seen = new Set<string>();
  const rows = pages.flatMap((page) =>
    page.results.filter((row) => {
      if (seen.has(row.id)) return false;
      seen.add(row.id);
      return true;
    }),
  );
  return {
    header,
    replies,
    hasUnseen,
    isRefreshing: () => refreshFlight.current !== null,
    rows: rows.sort(compareReplies),
    refresh,
    refreshing,
    refreshError,
    loadMore,
    capped: pages.length >= MAX_RETAINED_PAGES && pages.at(-1)?.next_cursor !== null,
  };
}
