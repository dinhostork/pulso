import {
  useInfiniteQuery,
  useQuery,
  useQueryClient,
  type InfiniteData,
} from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { ApiError } from "@/api/errors";
import { useMobileApi } from "@/api/MobileApiProvider";
import type { OpinionPage, PositionValue } from "@/api/types";
import { MAX_RETAINED_PAGES, nextRetainedCursor, queryKeys } from "@/server-state/query";
import { useSession } from "@/session/SessionProvider";

import { discussionReadMark, withConfirmedOpinion } from "./opinionCache";

type DiscussionData = InfiniteData<OpinionPage, string | null>;

const explicitOnly = {
  staleTime: Infinity,
  refetchOnMount: false,
  refetchOnWindowFocus: false,
  refetchOnReconnect: false,
} as const;

export function useStoryParticipation(accountId: string, storyId: string) {
  const api = useMobileApi();
  const client = useQueryClient();
  return useQuery({
    queryKey: queryKeys.participation(accountId, storyId),
    queryFn: async ({ signal }) => {
      const mark = discussionReadMark();
      const data = await api.participation(storyId, signal);
      return data.opinion?.state === "PUBLISHED"
        ? { ...data, opinion: withConfirmedOpinion(client, accountId, mark, data.opinion) }
        : data;
    },
    ...explicitOnly,
  });
}

export function useStoryOpinions(
  accountId: string,
  storyId: string,
  position: PositionValue | null,
) {
  const api = useMobileApi();
  const cache = useQueryClient();
  const { controller } = useSession();
  const key = useMemo(
    () => queryKeys.opinions(accountId, storyId, position),
    [accountId, storyId, position],
  );
  const read = useCallback(
    (signal: AbortSignal, cursor?: string) =>
      api.storyOpinions(storyId, { position, cursor, signal }),
    [api, position, storyId],
  );
  const query = useInfiniteQuery({
    queryKey: key,
    queryFn: async ({ pageParam, signal }) => {
      const mark = discussionReadMark();
      const page = await read(signal, pageParam ?? undefined);
      return {
        ...page,
        results: page.results.map((row) => withConfirmedOpinion(cache, accountId, mark, row)),
      };
    },
    initialPageParam: null as string | null,
    getNextPageParam: nextRetainedCursor,
    ...explicitOnly,
    // Fresh filter caches still stay put; a confirmed author write invalidates
    // every filter, including ones that were not mounted when it committed.
    refetchOnMount: true,
  });
  const [refreshing, setRefreshing] = useState(false);
  const [refreshError, setRefreshError] = useState<unknown>(null);
  const refreshAttempt = useRef<AbortController | null>(null);
  const pageAttempt = useRef(false);
  useEffect(
    () => () => {
      refreshAttempt.current?.abort();
      refreshAttempt.current = null;
    },
    [key],
  );

  const refresh = useCallback(async () => {
    refreshAttempt.current?.abort();
    const attempt = new AbortController();
    const epoch = controller.sessionEpoch();
    refreshAttempt.current = attempt;
    setRefreshing(true);
    setRefreshError(null);
    const isCurrent = () =>
      refreshAttempt.current === attempt && controller.sessionEpoch() === epoch;
    try {
      const mark = discussionReadMark();
      const page = await read(attempt.signal);
      if (!isCurrent()) return false;
      // Replace data only after a successful first page. An in-flight older
      // cursor must never append to the new chain or recreate a logged-out cache.
      await cache.cancelQueries({ queryKey: key, exact: true });
      if (!isCurrent()) return false;
      cache.setQueryData<DiscussionData>(key, {
        pages: [
          {
            ...page,
            results: page.results.map((row) => withConfirmedOpinion(cache, accountId, mark, row)),
          },
        ],
        pageParams: [null],
      });
      return true;
    } catch (error) {
      if (isCurrent()) setRefreshError(error);
      return false;
    } finally {
      if (isCurrent()) {
        refreshAttempt.current = null;
        setRefreshing(false);
      }
    }
  }, [accountId, cache, controller, key, read]);

  const fetchNext = query.fetchNextPage;
  function loadMore(retry = false) {
    if (pageAttempt.current || refreshing || query.isFetching || !query.hasNextPage) return;
    if (query.isFetchNextPageError && !retry) return;
    pageAttempt.current = true;
    void fetchNext({ cancelRefetch: false }).finally(() => {
      pageAttempt.current = false;
    });
  }

  const items = useMemo(() => {
    const seen = new Set<string>();
    return (query.data?.pages ?? []).flatMap((page) =>
      page.results.filter((opinion) => {
        if (seen.has(opinion.id)) return false;
        seen.add(opinion.id);
        return true;
      }),
    );
  }, [query.data]);

  const pages = query.data?.pages ?? [];
  const bound = pages.length >= MAX_RETAINED_PAGES && pages.at(-1)?.next_cursor != null;
  const pageStatus = bound
    ? "bound"
    : query.isFetchingNextPage
      ? "loading"
      : query.isFetchNextPageError
        ? query.error instanceof ApiError && query.error.code === "invalid_cursor"
          ? "expired"
          : "error"
        : query.hasNextPage
          ? "idle"
          : "end";
  return { query, items, pageStatus, refreshing, refreshError, refresh, loadMore } as const;
}
