import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { ApiError } from "@/api/errors";
import { useMobileApi } from "@/api/MobileApiProvider";
import type { PublishedOpinion } from "@/api/types";
import { queryKeys } from "@/server-state/query";

import { classifyOpinionWriteFailure, type OpinionWriteFailure } from "./errors";
import { applyConfirmedOpinion } from "./opinionCache";
import { useDiscussionAction } from "./useDiscussionAction";

type Intent = "mark" | "unmark" | "remark";
type Failure = { reason: OpinionWriteFailure; intent: Intent };

export function useRepresentsMe(
  accountId: string,
  opinion: PublishedOpinion,
  refresh: () => Promise<unknown>,
) {
  const client = useQueryClient();
  const api = useMobileApi();
  const { run, pending } = useDiscussionAction<Failure | false>(
    queryKeys.representsMeWrite(accountId, opinion.id),
  );
  const [failure, setFailure] = useState<Failure | null>(null);
  async function write(intent: Intent) {
    const result = await run(async (current) => {
      setFailure(null);
      async function set(selected: boolean): Promise<OpinionWriteFailure | null> {
        try {
          const confirmed = selected
            ? await api.setRepresentsMe(opinion.id)
            : await api.clearRepresentsMe(opinion.id);
          if (confirmed.opinion_id !== opinion.id || confirmed.represents_me !== selected)
            throw new ApiError("malformed_dto", "representation");
          if (current())
            applyConfirmedOpinion(client, accountId, opinion, {
              represents: {
                selected: confirmed.represents_me,
                count: confirmed.represents_count,
                outdated: false,
              },
            });
          return null;
        } catch (error) {
          let reason = classifyOpinionWriteFailure(error);
          if (!current()) return "session_changed";
          if (reason === "unconfirmed") {
            try {
              const latest = await api.opinion(opinion.id);
              if (!current()) return "session_changed";
              if (latest.state !== "PUBLISHED") return "conflict:opinion_not_open";
              applyConfirmedOpinion(client, accountId, opinion, {
                represents: {
                  selected: latest.viewer.represents_me,
                  outdated: latest.viewer.represents_me_outdated,
                  count: latest.represents_count,
                },
              });
              return latest.viewer.represents_me === selected ? null : "not_applied";
            } catch (readError) {
              const readFailure = classifyOpinionWriteFailure(readError);
              if (readFailure === "unavailable" || readFailure === "not_found")
                reason = readFailure;
            }
          }
          return reason;
        }
      }
      if (intent === "remark") {
        const cleared = await set(false);
        if (!current()) return false;
        if (cleared) return { reason: cleared, intent };
      }
      const next = intent === "remark" ? "mark" : intent;
      const reason = await set(next === "mark");
      return reason ? { reason, intent: next } : false;
    });
    if (result) {
      setFailure(result);
      if (
        result.reason === "unavailable" ||
        result.reason === "not_found" ||
        result.reason === "conflict:opinion_not_open"
      )
        await refresh();
    } else if (result === false) setFailure(null);
  }
  return { pending, failure, write };
}
