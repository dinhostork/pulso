import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { useMobileApi } from "@/api/MobileApiProvider";
import type { RecommendationPreferences, RecommendationPreferencesUpdate } from "@/api/types";
import { useDiscussionAction } from "@/features/opinions/useDiscussionAction";
import { useReadingCollection } from "@/features/reading/ReadingProvider";
import { queryKeys } from "@/server-state/query";

import { NOTICE_VERSION } from "./copy";
import { discardForYou } from "./forYouState";

/** `app_outdated`: the server requires a notice whose text this app does not have. */
export type NoticeStatus = "seen" | "required" | "app_outdated";

export function noticeStatus(preferences: RecommendationPreferences): NoticeStatus {
  if (preferences.notice_seen) return "seen";
  return preferences.notice_version === NOTICE_VERSION ? "required" : "app_outdated";
}

/** The server's preferences, read once for each session and then replaced by confirmed writes. */
export function usePreferences(accountId: string, enabled = true) {
  const api = useMobileApi();
  return useQuery({
    queryKey: queryKeys.recommendationPreferences(accountId),
    queryFn: ({ signal }) => api.recommendationPreferences(signal),
    enabled,
    staleTime: Infinity,
    gcTime: Infinity,
  });
}

/**
 * Preference updates and reset, one at a time for the account. Only a response
 * of the server changes what is shown. A failed write may still have reached
 * the server, so the preferences are read again. Resolves to whether the write
 * was confirmed; a write that outlives its session changes nothing. The For you
 * order came from the earlier preferences, so a confirmed write discards it.
 */
export function usePreferenceWrite(accountId: string) {
  const api = useMobileApi();
  const client = useQueryClient();
  const collection = useReadingCollection();
  const [failed, setFailed] = useState(false);
  const { run, pending } = useDiscussionAction<boolean>(queryKeys.recommendationWrite(accountId));

  async function write(
    request: () => Promise<RecommendationPreferences>,
    wasReset = false,
  ): Promise<boolean> {
    const key = queryKeys.recommendationPreferences(accountId);
    const confirmed = await run(async (current) => {
      setFailed(false);
      try {
        // A read that started before the write must not replace its result.
        await client.cancelQueries({ queryKey: key });
        const preferences = await request();
        if (!current()) return false;
        // What was collected under the earlier preferences is withdrawn, not sent.
        collection.stop();
        client.setQueryData(key, preferences);
        discardForYou(client, accountId, { forgetDismissals: wasReset });
        return true;
      } catch {
        if (current()) {
          setFailed(true);
          void client.invalidateQueries({ queryKey: key });
        }
        return false;
      }
    });
    return confirmed === true;
  }

  return {
    pending,
    failed,
    clearFailure: () => setFailed(false),
    update: (changes: RecommendationPreferencesUpdate) =>
      write(() => api.updateRecommendationPreferences(changes)),
    reset: () => write(() => api.resetRecommendation(), true),
  };
}
