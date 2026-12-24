import { skipToken, useQuery, type QueryClient } from "@tanstack/react-query";

import { queryKeys } from "@/server-state/query";

export type FeedMode = "for_you" | "latest";

/**
 * Where one "Not interested" choice is. The card is hidden in every phase but
 * `not_dismissed`, which restores it after a failed write.
 */
export type DismissalPhase =
  "dismissing" | "dismissed" | "undoing" | "not_undone" | "not_dismissed";

export interface ForYouState {
  /** The reader's last choice; For you until they choose. */
  mode: FeedMode;
  /** Identifies one For you order; a new number discards the list built from the old one. */
  selection: number;
  dismissals: Readonly<Record<string, DismissalPhase>>;
}

const INITIAL: ForYouState = { mode: "for_you", selection: 0, dismissals: {} };

/**
 * What the app itself knows about For you during one session. It lives in the
 * account's own query-cache entry, so a sign-out or account change clears it
 * with the rest of that account's state. Nothing here is read from the server.
 */
export function useForYouState(accountId: string): ForYouState {
  const { data } = useQuery<ForYouState>({
    queryKey: queryKeys.forYouState(accountId),
    queryFn: skipToken,
    staleTime: Infinity,
    gcTime: Infinity,
  });
  return data ?? INITIAL;
}

function update(
  client: QueryClient,
  accountId: string,
  change: (state: ForYouState) => Partial<ForYouState>,
): void {
  client.setQueryData<ForYouState>(queryKeys.forYouState(accountId), (state = INITIAL) => ({
    ...state,
    ...change(state),
  }));
}

export function chooseFeedMode(client: QueryClient, accountId: string, mode: FeedMode): void {
  update(client, accountId, () => ({ mode }));
}

/** `null` forgets the choice: the card is an ordinary one again. */
export function setDismissal(
  client: QueryClient,
  accountId: string,
  storyId: string,
  phase: DismissalPhase | null,
): void {
  update(client, accountId, ({ dismissals }) => {
    const { [storyId]: _, ...others } = dismissals;
    return { dismissals: phase === null ? others : { ...others, [storyId]: phase } };
  });
}

/**
 * Drops the loaded For you order, its cursor and any request for it. The next
 * list starts with a new request, at the top and with a new feed session.
 * Refetching instead would replace cards under the reader.
 */
export function discardForYou(
  client: QueryClient,
  accountId: string,
  { forgetDismissals }: { forgetDismissals: boolean },
): void {
  client.removeQueries({ queryKey: queryKeys.forYou(accountId), exact: true });
  update(client, accountId, ({ selection, dismissals }) => ({
    selection: selection + 1,
    dismissals: forgetDismissals ? {} : dismissals,
  }));
}
