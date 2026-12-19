import { useQuery } from "@tanstack/react-query";
import { useFocusEffect } from "expo-router";
import { useCallback, useRef, useState } from "react";

import { useMobileApi } from "@/api/MobileApiProvider";
import { queryKeys } from "@/server-state/query";

/**
 * The Story's Pulse: one query renders the whole screen. It refetches when the
 * screen regains focus and on pull-to-refresh, and after an own write has
 * invalidated it (`invalidateStoryPulse`). There is no polling, also while the
 * server reports `UPDATING`.
 */
export function usePulse(accountId: string, storyId: string) {
  const api = useMobileApi();
  const query = useQuery({
    queryKey: queryKeys.pulse(accountId, storyId),
    queryFn: ({ signal }) => api.pulse(storyId, signal),
    refetchInterval: false,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });
  const refetch = query.refetch;

  // The first focus is the mount, which already reads; later focuses refetch.
  const focusedBefore = useRef(false);
  useFocusEffect(
    useCallback(() => {
      if (focusedBefore.current) void refetch({ cancelRefetch: false });
      focusedBefore.current = true;
    }, [refetch]),
  );

  const [refreshing, setRefreshing] = useState(false);
  const refresh = useCallback(async () => {
    setRefreshing(true);
    try {
      await refetch();
    } finally {
      setRefreshing(false);
    }
  }, [refetch]);

  return { query, refreshing, refresh } as const;
}
