import { QueryClient, type DefaultError, type InfiniteData } from "@tanstack/react-query";

import { ApiError } from "@/api/errors";
import { isProductId } from "@/api/ids";
import { POSITION_VALUES, type Page, type PositionValue } from "@/api/types";

export const MAX_RETAINED_PAGES = 10;
export const MAX_FEED_PAGES = MAX_RETAINED_PAGES;

function accountScope(accountId: string): string {
  if (!isProductId(accountId)) {
    throw new TypeError("accountId must be a decimal-string ID");
  }
  return accountId;
}

function productId(value: string, name: string): string {
  if (!isProductId(value)) throw new TypeError(`${name} must be a decimal-string ID`);
  return value;
}

export const queryKeys = {
  account: (accountId: string) => ["account", accountScope(accountId)] as const,
  feed: (accountId: string) => [...queryKeys.account(accountId), "feed"] as const,
  forYou: (accountId: string) => [...queryKeys.account(accountId), "for-you"] as const,
  /** The chosen mode and the "Not interested" cards of this session; never sent or stored. */
  forYouState: (accountId: string) => [...queryKeys.account(accountId), "for-you-state"] as const,
  recommendationPreferences: (accountId: string) =>
    [...queryKeys.account(accountId), "recommendation-preferences"] as const,
  /** Mutation key: preference updates and reset share it, so they run one at a time. */
  recommendationWrite: (accountId: string) =>
    [...queryKeys.account(accountId), "recommendation-write"] as const,
  dismissalWrite: (accountId: string, storyId: string) =>
    [...queryKeys.account(accountId), "dismissal-write", productId(storyId, "storyId")] as const,
  story: (accountId: string, storyId: string) =>
    [...queryKeys.account(accountId), "story", productId(storyId, "storyId")] as const,
  sources: (accountId: string, storyId: string, synthesisId: string | null) =>
    [
      ...queryKeys.account(accountId),
      "story",
      productId(storyId, "storyId"),
      "sources",
      synthesisId === null ? null : productId(synthesisId, "synthesisId"),
    ] as const,
  opinionsForStory: (accountId: string, storyId: string) =>
    [...queryKeys.account(accountId), "opinions", productId(storyId, "storyId")] as const,
  opinions: (accountId: string, storyId: string, position: PositionValue | null) => {
    if (position !== null && !POSITION_VALUES.includes(position))
      throw new TypeError("invalid position filter");
    return [...queryKeys.opinionsForStory(accountId, storyId), position] as const;
  },
  participation: (accountId: string, storyId: string) =>
    [...queryKeys.account(accountId), "participation", productId(storyId, "storyId")] as const,
  pulse: (accountId: string, storyId: string) =>
    [...queryKeys.account(accountId), "pulse", productId(storyId, "storyId")] as const,
  /** Prefix of every cached Perspective detail of the account. */
  perspectives: (accountId: string) => [...queryKeys.account(accountId), "perspective"] as const,
  perspective: (accountId: string, perspectiveId: string) =>
    [...queryKeys.perspectives(accountId), productId(perspectiveId, "perspectiveId")] as const,
  /** Prefix of every cached Perspective member list of the account. */
  perspectiveMemberLists: (accountId: string) =>
    [...queryKeys.account(accountId), "perspective-members"] as const,
  perspectiveMembers: (accountId: string, perspectiveId: string) =>
    [
      ...queryKeys.perspectiveMemberLists(accountId),
      productId(perspectiveId, "perspectiveId"),
    ] as const,
  opinion: (accountId: string, opinionId: string) =>
    [...queryKeys.account(accountId), "opinion", productId(opinionId, "opinionId")] as const,
  replies: (accountId: string, opinionId: string) =>
    [...queryKeys.account(accountId), "replies", productId(opinionId, "opinionId")] as const,
  replyWindowDirty: (accountId: string, opinionId: string) =>
    [
      ...queryKeys.account(accountId),
      "reply-window-dirty",
      productId(opinionId, "opinionId"),
    ] as const,
  opinionWrite: (accountId: string, storyId: string) =>
    [...queryKeys.account(accountId), "opinion-write", productId(storyId, "storyId")] as const,
  replyWrite: (accountId: string, opinionId: string) =>
    [...queryKeys.account(accountId), "reply-write", productId(opinionId, "opinionId")] as const,
  representsMeWrite: (accountId: string, opinionId: string) =>
    [
      ...queryKeys.account(accountId),
      "represents-me-write",
      productId(opinionId, "opinionId"),
    ] as const,
  reportWrite: (accountId: string, kind: "opinion" | "reply", id: string) => {
    if (kind !== "opinion" && kind !== "reply") throw new TypeError("invalid report target");
    return [
      ...queryKeys.account(accountId),
      "report-write",
      kind,
      productId(id, "targetId"),
    ] as const;
  },
  profileWrite: (accountId: string) => [...queryKeys.account(accountId), "profile-write"] as const,
  bookmarks: (accountId: string) => [...queryKeys.account(accountId), "bookmarks"] as const,
  /** Bookmark states this device's writes confirmed, for ordering them against older reads. */
  bookmarkConfirmations: (accountId: string) =>
    [...queryKeys.account(accountId), "bookmark-confirmations"] as const,
  /** Mutation key (not a query): every Bookmark write for one Story, from any screen. */
  bookmarkWrite: (accountId: string, storyId: string) =>
    [...queryKeys.account(accountId), "bookmark-write", productId(storyId, "storyId")] as const,
};

type OpinionMutationKey = ReturnType<
  (typeof queryKeys)[
    | "opinionWrite"
    | "replyWrite"
    | "representsMeWrite"
    | "reportWrite"
    | "profileWrite"
    | "recommendationWrite"
    | "dismissalWrite"]
>;

/** The same resource/account writes run serially; failed writes never queue for later replay. */
export function opinionWriteOptions(mutationKey: OpinionMutationKey) {
  return {
    mutationKey,
    scope: { id: mutationKey.join(":") },
    retry: false,
    networkMode: "always",
  } as const;
}

export function readRetry(failureCount: number, error: DefaultError): boolean {
  if (failureCount >= 2 || !(error instanceof ApiError)) return false;
  if (error.kind === "network" || error.kind === "timeout") return true;
  return error.kind === "http" && (error.status === 429 || (error.status ?? 0) >= 500);
}

export function idempotentWriteRetry(failureCount: number, error: DefaultError): boolean {
  if (failureCount >= 1 || !(error instanceof ApiError)) return false;
  return (
    error.kind === "network" ||
    error.kind === "timeout" ||
    (error.kind === "http" && (error.status ?? 0) >= 500)
  );
}

export function readRetryDelay(attempt: number, error: DefaultError): number {
  if (error instanceof ApiError && error.status === 429 && error.retryAfterSeconds !== undefined) {
    return Math.min(error.retryAfterSeconds * 1000, 30_000);
  }
  return Math.min(500 * 2 ** attempt, 5_000);
}

export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: readRetry, retryDelay: readRetryDelay, staleTime: 30_000 },
      mutations: { retry: false },
    },
  });
}

export const queryClient = createQueryClient();

export function nextCursor<T>(page: Page<T>): string | undefined {
  return page.next_cursor ?? undefined;
}

/**
 * Drops everything cached for an account that is leaving: its queries and its
 * mutation records, so a pending or failed write can never surface (or be
 * resumed) under the next account.
 */
export async function clearAccountServerState(client: QueryClient, accountId: string) {
  const queryKey = queryKeys.account(accountId);
  const mutations = client.getMutationCache();
  for (const mutation of mutations.findAll({ mutationKey: queryKey })) mutations.remove(mutation);
  await client.cancelQueries({ queryKey });
  client.removeQueries({ queryKey });
}

/** Stop rather than evict the newest pages of an explicitly refreshed chain. */
export function nextRetainedCursor<T>(lastPage: Page<T>, pages: readonly Page<T>[]) {
  return pages.length < MAX_RETAINED_PAGES ? nextCursor(lastPage) : undefined;
}

export function capRetainedPages<T>(
  data: InfiniteData<T, string | null>,
): InfiniteData<T, string | null> {
  if (data.pages.length <= MAX_RETAINED_PAGES) return data;
  return {
    pages: data.pages.slice(0, MAX_RETAINED_PAGES),
    pageParams: data.pageParams.slice(0, MAX_RETAINED_PAGES),
  };
}

/** Compatibility for existing Feed cache writes. */
export const capFeedPages = capRetainedPages;
