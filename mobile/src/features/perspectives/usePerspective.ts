import {
  useInfiniteQuery,
  useQuery,
  useQueryClient,
  type QueryClient,
} from "@tanstack/react-query";
import { useCallback, useMemo, useRef, useState } from "react";

import { useMobileApi } from "@/api/MobileApiProvider";
import type { PerspectiveDetail, Pulse } from "@/api/types";
import { discussionReadMark, withConfirmedOpinion } from "@/features/opinions/opinionCache";
import { MAX_RETAINED_PAGES, nextRetainedCursor, queryKeys } from "@/server-state/query";

import { classifyEngineReadFailure, resetMembersOnGenerationChange } from "./engineCache";

const explicitOnly = {
  staleTime: Infinity,
  refetchInterval: false,
  refetchOnWindowFocus: false,
  refetchOnReconnect: false,
} as const;

/**
 * One Perspective's details: one detail query and its member pages, never a
 * request per member. Reads run on mount and on pull-to-refresh only; there is
 * no polling, also while the server reports `UPDATING`. Representatives and
 * members carry the Phase 4 Opinion DTO, so confirmed marks and reports from
 * this device are applied to them exactly as on the Phase 4 list.
 */
export function usePerspective(accountId: string, perspectiveId: string) {
  const api = useMobileApi();
  const client = useQueryClient();
  const detail = useQuery({
    queryKey: queryKeys.perspective(accountId, perspectiveId),
    queryFn: async ({ signal }): Promise<PerspectiveDetail> => {
      const mark = discussionReadMark();
      const data = await api.perspective(perspectiveId, signal);
      return {
        ...data,
        representatives: data.representatives.map((row) =>
          withConfirmedOpinion(client, accountId, mark, row),
        ),
      };
    },
    ...explicitOnly,
  });

  const membersKey = queryKeys.perspectiveMembers(accountId, perspectiveId);
  const members = useInfiniteQuery({
    queryKey: membersKey,
    queryFn: async ({ pageParam, signal }) => {
      const mark = discussionReadMark();
      const page = await api.perspectiveMembers(perspectiveId, {
        cursor: pageParam ?? undefined,
        signal,
      });
      return {
        ...page,
        results: page.results.map((row) => withConfirmedOpinion(client, accountId, mark, row)),
      };
    },
    initialPageParam: null as string | null,
    getNextPageParam: nextRetainedCursor,
    ...explicitOnly,
  });

  const pageAttempt = useRef(false);
  const fetchNext = members.fetchNextPage;
  const loadMore = useCallback(
    (retry = false) => {
      if (pageAttempt.current || members.isFetching || !members.hasNextPage) return;
      if (members.isFetchNextPageError && !retry) return;
      pageAttempt.current = true;
      void fetchNext({ cancelRefetch: false })
        .then(async (result) => {
          // A cursor from a superseded generation: restart silently from the first page.
          if (result.isError)
            await resetMembersOnGenerationChange(client, accountId, perspectiveId, result.error);
        })
        .finally(() => {
          pageAttempt.current = false;
        });
    },
    [accountId, client, fetchNext, members, perspectiveId],
  );

  const [refreshing, setRefreshing] = useState(false);
  const refetchDetail = detail.refetch;
  const refresh = useCallback(async () => {
    setRefreshing(true);
    try {
      // The member chain restarts from the first page with the new details.
      await Promise.all([
        refetchDetail(),
        client.resetQueries({ queryKey: membersKey, exact: true }),
      ]);
    } finally {
      setRefreshing(false);
    }
  }, [client, membersKey, refetchDetail]);

  const items = useMemo(() => {
    const seen = new Set<string>();
    return (members.data?.pages ?? []).flatMap((page) =>
      page.results.filter((opinion) => {
        if (seen.has(opinion.id)) return false;
        seen.add(opinion.id);
        return true;
      }),
    );
  }, [members.data]);

  const pages = members.data?.pages ?? [];
  const bound = pages.length >= MAX_RETAINED_PAGES && pages.at(-1)?.next_cursor != null;
  const memberFailure = members.isFetchNextPageError
    ? classifyEngineReadFailure(members.error)
    : null;
  const pageStatus = bound
    ? "bound"
    : members.isFetchingNextPage || memberFailure === "generation_changed"
      ? "loading"
      : members.isFetchNextPageError
        ? memberFailure === "invalid_cursor"
          ? "expired"
          : "error"
        : members.hasNextPage
          ? "idle"
          : "end";

  return { detail, members, items, pageStatus, loadMore, refreshing, refresh } as const;
}

/**
 * The Story behind a Perspective the device has already seen: from its own
 * cached details, a cached Pulse that lists it, or a cached Perspective that
 * links to it. A changed or missing Perspective answers without a Story, so
 * this is how "Back to the Pulse" finds its way; `null` when nothing is known.
 */
export function knownStoryId(
  client: QueryClient,
  accountId: string,
  perspectiveId: string,
): string | null {
  const own = client.getQueryData<PerspectiveDetail>(
    queryKeys.perspective(accountId, perspectiveId),
  );
  if (own) return own.story_id;
  for (const [, pulse] of client.getQueriesData<Pulse>({
    queryKey: [...queryKeys.account(accountId), "pulse"],
  })) {
    if (
      pulse?.perspectives.by_position.some((group) =>
        group.items.some((item) => item.id === perspectiveId),
      )
    )
      return pulse.story_id;
  }
  for (const [, other] of client.getQueriesData<PerspectiveDetail>({
    queryKey: queryKeys.perspectives(accountId),
  })) {
    if (
      other &&
      (other.counterpoint?.id === perspectiveId ||
        other.counterpoint_of.some((ref) => ref.id === perspectiveId))
    )
      return other.story_id;
  }
  return null;
}
