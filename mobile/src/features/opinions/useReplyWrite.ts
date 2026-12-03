import { useMutation, useMutationState, useQueryClient } from "@tanstack/react-query";
import { useRef } from "react";

import { useMobileApi } from "@/api/MobileApiProvider";
import { ApiError } from "@/api/errors";
import type { Opinion, Reply } from "@/api/types";
import { MAX_RETAINED_PAGES, opinionWriteOptions, queryKeys } from "@/server-state/query";
import { useSession } from "@/session/SessionProvider";

import { discussionReadMark, withConfirmedOpinion, withConfirmedReply } from "./opinionCache";
import { classifyOpinionWriteFailure, type OpinionWriteFailure } from "./errors";
import { isComplete, updateParentPages, updateReplyWindow, type ReplyWindow } from "./replyCache";

export type ReplyIntent =
  | { kind: "send"; requestId: string; body: string }
  | { kind: "edit"; id: string; revision: number; body: string }
  | { kind: "delete"; id: string };

type ReplyResult = { kind: "saved" } | { kind: "failed"; reason: OpinionWriteFailure };
const changed: ReplyResult = { kind: "failed", reason: "session_changed" };

export function useReplyWrite(accountId: string, opinionId: string) {
  const api = useMobileApi();
  const client = useQueryClient();
  const { controller } = useSession();
  const mutationKey = queryKeys.replyWrite(accountId, opinionId);
  const headerKey = queryKeys.opinion(accountId, opinionId);
  const repliesKey = queryKeys.replies(accountId, opinionId);
  const dirtyKey = queryKeys.replyWindowDirty(accountId, opinionId);
  const task = useRef<(() => Promise<ReplyResult>) | null>(null);
  const mutation = useMutation({
    ...opinionWriteOptions(mutationKey),
    gcTime: 0,
    mutationFn: () => task.current?.() ?? Promise.resolve(changed),
  });
  const pending =
    useMutationState({ filters: { mutationKey, exact: true, status: "pending" } }).length > 0;

  async function write(intent: ReplyIntent): Promise<ReplyResult | null> {
    if (task.current || client.isMutating({ mutationKey, exact: true })) return null;
    const epoch = controller.sessionEpoch();
    const current = () => {
      const state = controller.snapshot();
      return (
        state.status === "authenticated" &&
        state.account.id === accountId &&
        controller.sessionEpoch() === epoch
      );
    };

    async function refreshParent() {
      if (!current()) return;
      const previous = client.getQueryData<Opinion>(headerKey);
      await client.cancelQueries({ queryKey: headerKey, exact: true });
      if (!current()) return;
      const mark = discussionReadMark();
      let latest: Opinion | null = null;
      try {
        latest = await client.fetchQuery({
          queryKey: headerKey,
          queryFn: async ({ signal }) =>
            withConfirmedOpinion(client, accountId, mark, await api.opinion(opinionId, signal)),
          staleTime: 0,
          retry: false,
        });
      } catch (error) {
        // A tombstone without visible replies is no longer readable.
        if (!(error instanceof ApiError) || error.status !== 404) return;
      }
      if (!current() || (!latest && !previous)) return;
      const parent = (latest ?? previous)!;
      const prefix = queryKeys.opinionsForStory(accountId, parent.story_id);
      await client.cancelQueries({ queryKey: prefix });
      if (!current()) return;
      updateParentPages(
        client,
        accountId,
        parent,
        latest && withConfirmedOpinion(client, accountId, mark, latest),
      );
      if (previous?.state !== latest?.state) {
        // Visibility/filter membership changed. Reload rather than replacing
        // a viewer's published card with a filtered-out tombstone.
        void client.invalidateQueries({ queryKey: prefix });
      }
    }

    async function putWindow(window: ReplyWindow, mark: number) {
      if (!current()) return;
      await client.cancelQueries({ queryKey: repliesKey, exact: true });
      if (current()) {
        client.setQueryData(repliesKey, {
          ...window,
          pages: window.pages.map((page) => ({
            ...page,
            results: page.results.map((row) => withConfirmedReply(client, accountId, mark, row)),
          })),
        });
        client.setQueryData(dirtyKey, false);
      }
    }

    task.current = async () => {
      if (!current()) return changed;
      let row: Reply | null = null;
      try {
        if (intent.kind === "send") {
          row = await api.createReply(opinionId, {
            client_request_id: intent.requestId,
            body: intent.body,
          });
        } else if (intent.kind === "edit") {
          row = await api.editReply(intent.id, {
            expected_revision: intent.revision,
            body: intent.body,
          });
        } else {
          await api.deleteReply(intent.id);
        }
      } catch (error) {
        const reason = classifyOpinionWriteFailure(error);
        if (!current() || reason === "session_changed") return changed;
        if (reason === "conflict:opinion_not_open") await refreshParent();
        if (reason !== "unconfirmed") return current() ? { kind: "failed", reason } : changed;
        try {
          // Old cursors freeze the server watermark before the write. Walk
          // a new chain to its last reachable page, never beyond the cap.
          const mark = discussionReadMark();
          const window: ReplyWindow = { pages: [], pageParams: [] };
          let cursor: string | null = null;
          do {
            if (!current()) return changed;
            const page = await api.replies(opinionId, { cursor: cursor ?? undefined });
            window.pages.push(page);
            window.pageParams.push(cursor);
            cursor = page.next_cursor;
          } while (cursor !== null && window.pages.length < MAX_RETAINED_PAGES);
          if (!current()) return changed;
          const items = window.pages.flatMap((page) => page.results);
          const found =
            intent.kind === "send"
              ? items.find(
                  (item) =>
                    item.viewer.is_author &&
                    item.viewer.client_request_id === intent.requestId &&
                    item.body === intent.body,
                )
              : items.find((item) => item.id === intent.id);
          const applied =
            intent.kind === "edit"
              ? found?.body === intent.body
              : intent.kind === "send" && found !== undefined;
          // The public list hides moderated replies as well as deletions.
          // Absence cannot prove an ambiguous delete erased the body.
          const cannotProve =
            !isComplete(window) ||
            (intent.kind === "delete" && !found) ||
            (intent.kind === "send" &&
              items.some(
                (item) =>
                  item.viewer.is_author &&
                  item.body === intent.body &&
                  !item.viewer.client_request_id,
              ));
          await putWindow(window, mark);
          await refreshParent();
          if (!current()) return changed;
          if (applied) return { kind: "saved" };
          return { kind: "failed", reason: cannotProve ? "unconfirmed" : "not_applied" };
        } catch (readError) {
          if (!current()) return changed;
          // On archive the reply read cannot confirm a deletion. Repeating
          // the same DELETE is safe even when the Story cannot be read.
          if (intent.kind !== "delete" && readError instanceof ApiError && readError.status === 410)
            return { kind: "failed", reason: "unavailable" };
          return { kind: "failed", reason: "unconfirmed" };
        }
      }
      if (!current()) return changed;
      await client.cancelQueries({ queryKey: repliesKey, exact: true });
      if (!current()) return changed;
      const window = client.getQueryData<ReplyWindow>(repliesKey);
      if (
        window &&
        (intent.kind !== "send" || (isComplete(window) && !client.getQueryData(dirtyKey)))
      ) {
        client.setQueryData(
          repliesKey,
          updateReplyWindow(window, row, intent.kind === "send" ? row!.id : intent.id),
        );
      } else if (intent.kind === "send") {
        // Keep existing cursor pages intact; their watermark excludes this
        // new reply. At the end of the chain offer a fresh, explicit load.
        client.setQueryData(dirtyKey, true);
      }
      await refreshParent();
      return current() ? { kind: "saved" } : changed;
    };
    try {
      return await mutation.mutateAsync();
    } finally {
      task.current = null;
    }
  }
  return { pending, write };
}
