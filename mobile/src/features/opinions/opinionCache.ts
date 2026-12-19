import type { InfiniteData, QueryClient } from "@tanstack/react-query";

import type {
  Opinion,
  OpinionPage,
  Participation,
  PerspectiveDetail,
  PerspectiveMemberPage,
  PublishedOpinion,
  Reply,
  ReplyPage,
} from "@/api/types";
import { queryKeys } from "@/server-state/query";

type OpinionPatch = {
  reported?: true;
  represents?: { selected: boolean; count: number; outdated: boolean };
};
type Stamp = { patch: OpinionPatch; order: number };
type Confirmations = Record<string, Stamp>;

let order = 0;

export function discussionReadMark() {
  return order;
}

function key(accountId: string) {
  return [...queryKeys.account(accountId), "discussion-confirmations"] as const;
}

function record(
  client: QueryClient,
  accountId: string,
  kind: "opinion" | "reply",
  id: string,
  patch: OpinionPatch,
) {
  // Stamp fields separately so a later report cannot extend an older mark
  // confirmation's authority over a newer server read.
  const update: Confirmations = {};
  if (patch.reported)
    update[`${kind}:${id}:report`] = { patch: { reported: true }, order: ++order };
  if (patch.represents)
    update[`${kind}:${id}:represent`] = { patch: { represents: patch.represents }, order: ++order };
  client.setQueryData<Confirmations>(key(accountId), (current) => ({ ...current, ...update }));
}

function patchOpinion<T extends Opinion>(opinion: T, patch: OpinionPatch): T {
  if (opinion.state !== "PUBLISHED") return opinion;
  const mark = patch.represents;
  return {
    ...opinion,
    represents_count: mark?.count ?? opinion.represents_count,
    viewer: {
      ...opinion.viewer,
      reported: patch.reported ?? opinion.viewer.reported,
      represents_me: mark?.selected ?? opinion.viewer.represents_me,
      represents_me_outdated: mark?.outdated ?? opinion.viewer.represents_me_outdated,
    },
  };
}

export function withConfirmedOpinion<T extends Opinion>(
  client: QueryClient,
  accountId: string,
  mark: number,
  opinion: T,
): T {
  const data = client.getQueryData<Confirmations>(key(accountId));
  const report = data?.[`opinion:${opinion.id}:report`];
  const represents = data?.[`opinion:${opinion.id}:represent`];
  if (!(report && report.order > mark) && !(represents && represents.order > mark)) return opinion;
  return patchOpinion(opinion, {
    reported: report && report.order > mark ? report.patch.reported : undefined,
    represents: represents && represents.order > mark ? represents.patch.represents : undefined,
  });
}

export function withConfirmedReply(
  client: QueryClient,
  accountId: string,
  mark: number,
  reply: Reply,
): Reply {
  const report = client.getQueryData<Confirmations>(key(accountId))?.[`reply:${reply.id}:report`];
  return report && report.order > mark
    ? { ...reply, viewer: { ...reply.viewer, reported: true } }
    : reply;
}

export function applyConfirmedOpinion(
  client: QueryClient,
  accountId: string,
  target: Pick<Opinion, "id" | "story_id">,
  patch: OpinionPatch,
) {
  record(client, accountId, "opinion", target.id, patch);
  const patchMatching = <T extends Opinion>(opinion: T): T =>
    opinion.id === target.id ? patchOpinion(opinion, patch) : opinion;
  const holds = (rows: readonly Opinion[]) => rows.some((row) => row.id === target.id);
  client.setQueryData<Opinion>(
    queryKeys.opinion(accountId, target.id),
    (opinion) => opinion && patchMatching(opinion),
  );
  client.setQueriesData<InfiniteData<OpinionPage>>(
    { queryKey: queryKeys.opinionsForStory(accountId, target.story_id) },
    (data) =>
      data && data.pages.some((page) => page.results.some((row) => row.id === target.id))
        ? {
            ...data,
            pages: data.pages.map((page) => ({
              ...page,
              results: page.results.map(patchMatching),
            })),
          }
        : data,
  );
  // Perspective representatives and member pages embed the same Opinion DTO (#99).
  client.setQueriesData<PerspectiveDetail>(
    { queryKey: queryKeys.perspectives(accountId) },
    (data) =>
      data && data.story_id === target.story_id && holds(data.representatives)
        ? { ...data, representatives: data.representatives.map(patchMatching<PublishedOpinion>) }
        : data,
  );
  client.setQueriesData<InfiniteData<PerspectiveMemberPage>>(
    { queryKey: queryKeys.perspectiveMemberLists(accountId) },
    (data) =>
      data && data.pages.some((page) => holds(page.results))
        ? {
            ...data,
            pages: data.pages.map((page) => ({
              ...page,
              results: page.results.map(patchMatching<PublishedOpinion>),
            })),
          }
        : data,
  );
  client.setQueryData<Participation>(queryKeys.participation(accountId, target.story_id), (data) =>
    data?.opinion?.state === "PUBLISHED" && data.opinion.id === target.id
      ? { ...data, opinion: patchMatching(data.opinion) }
      : data,
  );
}

export function applyConfirmedReplyReport(
  client: QueryClient,
  accountId: string,
  opinionId: string,
  replyId: string,
) {
  const mark = discussionReadMark();
  record(client, accountId, "reply", replyId, { reported: true });
  client.setQueryData<InfiniteData<ReplyPage>>(
    queryKeys.replies(accountId, opinionId),
    (data) =>
      data && {
        ...data,
        pages: data.pages.map((page) => ({
          ...page,
          results: page.results.map((reply) => withConfirmedReply(client, accountId, mark, reply)),
        })),
      },
  );
}
