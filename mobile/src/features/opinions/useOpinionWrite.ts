import { useMutation, useMutationState, useQueryClient } from "@tanstack/react-query";
import { useRef } from "react";

import type { MobileApi } from "@/api/client";
import { useMobileApi } from "@/api/MobileApiProvider";
import type { Opinion, Participation, PositionValue } from "@/api/types";
import { opinionWriteOptions, queryKeys } from "@/server-state/query";
import { invalidateStoryPulse } from "@/features/perspectives/engineCache";
import { useSession } from "@/session/SessionProvider";

import { classifyOpinionWriteFailure, type OpinionWriteFailure } from "./errors";

type Argument = { body: string; position: PositionValue };
export type OpinionIntent =
  | ({ kind: "publish"; requestId: string } & Argument)
  | ({ kind: "edit"; opinionId: string; revision: number } & Argument)
  | { kind: "delete"; opinionId: string };

type Result =
  | { kind: "saved"; reconciled: boolean }
  | { kind: "failed"; reason: OpinionWriteFailure; participation?: Participation };

const sessionChanged: Result = { kind: "failed", reason: "session_changed" };

function matches(intent: OpinionIntent, participation: Participation): boolean {
  const current = participation.opinion;
  if (intent.kind === "delete")
    return current?.id !== intent.opinionId || current.state === "DELETED";
  return (
    current?.state === "PUBLISHED" &&
    (intent.kind === "publish" || current.id === intent.opinionId) &&
    current.position === intent.position &&
    current.body === intent.body
  );
}

async function send(api: MobileApi, storyId: string, intent: OpinionIntent) {
  switch (intent.kind) {
    case "publish":
      return api.publishOpinion(storyId, {
        client_request_id: intent.requestId,
        position: intent.position,
        body: intent.body,
      });
    case "edit":
      return api.editOpinion(intent.opinionId, {
        expected_revision: intent.revision,
        position: intent.position,
        body: intent.body,
      });
    case "delete":
      await api.deleteOpinion(intent.opinionId);
      return null;
  }
}

function afterWrite(
  storyId: string,
  previous: Participation | undefined,
  opinion: Opinion,
): Participation {
  const available = previous?.story_available ?? true;
  return {
    story_id: storyId,
    story_available: available,
    can_publish: available && opinion.state === "DELETED",
    blocked_reason: !available
      ? "story_unavailable"
      : opinion.state === "PUBLISHED"
        ? "opinion_exists"
        : opinion.state === "REMOVED"
          ? "opinion_removed"
          : null,
    position: opinion.position,
    opinion,
  };
}

/** Scope all author writes to the same account and Story, including future card actions. */
export function useOpinionWrite(accountId: string, storyId: string) {
  const api = useMobileApi();
  const client = useQueryClient();
  const { controller } = useSession();
  const mutationKey = queryKeys.opinionWrite(accountId, storyId);
  const participationKey = queryKeys.participation(accountId, storyId);
  // Keep the draft with the caller. Mutation variables never carry its text.
  const attempt = useRef<(() => Promise<Result>) | null>(null);
  const mutation = useMutation({
    ...opinionWriteOptions(mutationKey),
    gcTime: 0,
    mutationFn: () => attempt.current?.() ?? Promise.resolve(sessionChanged),
  });
  const pending =
    useMutationState({
      filters: { mutationKey, exact: true, status: "pending" },
    }).length > 0;

  async function write(intent: OpinionIntent): Promise<Result | null> {
    if (attempt.current || client.isMutating({ mutationKey, exact: true })) return null;
    const epoch = controller.sessionEpoch();
    const current = () => {
      const state = controller.snapshot();
      return (
        state.status === "authenticated" &&
        state.account.id === accountId &&
        controller.sessionEpoch() === epoch
      );
    };
    const commit = async (value: Participation, changed: boolean) => {
      if (!current()) return;
      await client.cancelQueries({ queryKey: participationKey, exact: true });
      if (!current()) return;
      client.setQueryData(participationKey, value);
      if (changed) {
        void client.invalidateQueries({ queryKey: queryKeys.opinionsForStory(accountId, storyId) });
        void invalidateStoryPulse(client, accountId, storyId);
        const opinionId = intent.kind === "publish" ? value.opinion?.id : intent.opinionId;
        if (opinionId) {
          void client.invalidateQueries({
            queryKey: queryKeys.opinion(accountId, opinionId),
            exact: true,
          });
        }
      }
    };

    attempt.current = async () => {
      if (!current()) return sessionChanged;
      let confirmed: Opinion | null;
      try {
        confirmed = await send(api, storyId, intent);
      } catch (error) {
        const reason = classifyOpinionWriteFailure(error);
        if (!current() || reason === "session_changed") return sessionChanged;
        if (
          reason !== "unconfirmed" &&
          reason !== "conflict:opinion_exists" &&
          reason !== "conflict:opinion_not_open"
        ) {
          return { kind: "failed", reason };
        }
        let latest: Participation;
        try {
          latest = await api.participation(storyId);
        } catch {
          return current() ? { kind: "failed", reason } : sessionChanged;
        }
        if (!current()) return sessionChanged;
        const applied = reason === "unconfirmed" && matches(intent, latest);
        await commit(latest, applied || reason !== "unconfirmed");
        if (!current()) return sessionChanged;
        return applied
          ? { kind: "saved", reconciled: true }
          : {
              kind: "failed",
              reason: reason === "unconfirmed" ? "not_applied" : reason,
              participation: latest,
            };
      }
      if (!current()) return sessionChanged;
      if (confirmed?.state === "PUBLISHED") {
        const previous = client.getQueryData<Participation>(participationKey);
        await commit(afterWrite(storyId, previous, confirmed), true);
      } else {
        // DELETE has no response body. A successful old publish can also
        // replay as a tombstone after a later server-side moderation/deletion.
        try {
          const latest = await api.participation(storyId);
          await commit(latest, true);
          if (!current()) return sessionChanged;
          if (confirmed)
            return { kind: "failed", reason: "conflict:opinion_not_open", participation: latest };
        } catch {
          if (!current()) return sessionChanged;
          const previous = client.getQueryData<Participation>(participationKey);
          if (intent.kind === "delete" && previous?.opinion?.id === intent.opinionId) {
            const deleted: Opinion = {
              id: previous.opinion.id,
              story_id: storyId,
              state: "DELETED",
              created_at: previous.opinion.created_at,
              edited_at: previous.opinion.edited_at,
              reply_count: previous.opinion.reply_count,
              author: null,
              position: null,
              body: null,
              revision: null,
              represents_count: null,
              viewer: {
                is_author: true,
                represents_me: false,
                represents_me_outdated: false,
                reported: previous.opinion.viewer.reported,
              },
            };
            await commit(afterWrite(storyId, previous, deleted), true);
          } else {
            void client.invalidateQueries({ queryKey: participationKey, exact: true });
            void client.invalidateQueries({
              queryKey: queryKeys.opinionsForStory(accountId, storyId),
            });
            void invalidateStoryPulse(client, accountId, storyId);
          }
          if (confirmed) return { kind: "failed", reason: "conflict:opinion_not_open" };
        }
      }
      return current() ? { kind: "saved", reconciled: false } : sessionChanged;
    };
    try {
      return await mutation.mutateAsync();
    } finally {
      attempt.current = null;
    }
  }

  return { pending, write };
}
