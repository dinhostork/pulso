import {
  decodeBookmarkResult,
  decodeDismissalResult,
  decodeForYouPage,
  decodeOpinion,
  decodeOpinionPage,
  decodeParticipation,
  decodePerspective,
  decodePerspectiveMemberPage,
  decodePulse,
  decodeReadingEventsResponse,
  decodeRecommendationPreferences,
  decodeReply,
  decodeReplyPage,
  decodeReportResult,
  decodeRepresentsMeResult,
  decodeSessionAccount,
  decodeFeedImpressionResponse,
  decodeFeedPage,
  decodeSavedPage,
  decodeSourcePage,
  decodeStoryDetail,
} from "./decoders";
import { isProductId } from "./ids";
import type { Transport } from "./transport";
import {
  POSITION_VALUES,
  type PositionValue,
  type ReportReason,
  type BookmarkResult,
  type DismissalResult,
  type FeedImpressionEvent,
  type FeedImpressionResponse,
  type FeedPage,
  type ForYouPage,
  type Page,
  type ReadingEvent,
  type ReadingEventsResponse,
  type RecommendationPreferences,
  type RecommendationPreferencesUpdate,
  type SavedEntry,
  type SourceArticle,
  type StoryDetail,
} from "./types";

function positiveId(value: string, name: string): string {
  if (!isProductId(value)) throw new TypeError(`${name} must be a decimal-string ID`);
  return value;
}

function pagePath(
  path: string,
  input: {
    cursor?: string;
    limit?: number;
    synthesisId?: string;
    position?: PositionValue | null;
  } = {},
) {
  const parameters = new URLSearchParams();
  if (input.cursor) parameters.set("cursor", input.cursor);
  if (input.limit !== undefined) parameters.set("limit", String(input.limit));
  if (input.synthesisId)
    parameters.set("synthesis_id", positiveId(input.synthesisId, "synthesisId"));
  if (input.position != null) {
    if (!POSITION_VALUES.includes(input.position)) throw new TypeError("invalid position filter");
    parameters.set("position", input.position);
  }
  const query = parameters.toString();
  return query ? `${path}?${query}` : path;
}

type PageInput = { cursor?: string; limit?: number; signal?: AbortSignal };
type ReplyWrite = { body: string; client_request_id: string };
type ReplyEdit = { body: string; expected_revision: number };

const storyPath = (id: string) => `/api/stories/${positiveId(id, "storyId")}`;
const opinionPath = (id: string) => `/api/opinions/${positiveId(id, "opinionId")}`;
const replyPath = (id: string) => `/api/replies/${positiveId(id, "replyId")}`;
const dismissalPath = (id: string) => `/api/recommendation/dismissals/${positiveId(id, "storyId")}`;
const perspectivePath = (id: string) => `/api/perspectives/${positiveId(id, "perspectiveId")}`;

export function createMobileApi(transport: Transport) {
  return {
    feed(input: { cursor?: string; limit?: number; signal?: AbortSignal } = {}): Promise<FeedPage> {
      return transport.request({
        operation: "feed.read",
        path: pagePath("/api/feed", input),
        signal: input.signal,
        decode: decodeFeedPage,
      });
    },
    story(storyId: string, signal?: AbortSignal): Promise<StoryDetail> {
      return transport.request({
        operation: "story.read",
        path: `/api/stories/${positiveId(storyId, "storyId")}`,
        signal,
        decode: decodeStoryDetail,
      });
    },
    sources(
      storyId: string,
      input: { cursor?: string; limit?: number; synthesisId?: string; signal?: AbortSignal } = {},
    ): Promise<Page<SourceArticle>> {
      return transport.request({
        operation: "story.sources.read",
        path: pagePath(`/api/stories/${positiveId(storyId, "storyId")}/sources`, input),
        signal: input.signal,
        decode: decodeSourcePage,
      });
    },
    bookmarks(
      input: { cursor?: string; limit?: number; signal?: AbortSignal } = {},
    ): Promise<Page<SavedEntry>> {
      return transport.request({
        operation: "bookmarks.read",
        path: pagePath("/api/bookmarks", input),
        signal: input.signal,
        decode: decodeSavedPage,
      });
    },
    saveBookmark(storyId: string, signal?: AbortSignal): Promise<BookmarkResult> {
      return transport.request({
        operation: "bookmark.save",
        path: `/api/bookmarks/${positiveId(storyId, "storyId")}`,
        method: "PUT",
        signal,
        decode: decodeBookmarkResult,
      });
    },
    removeBookmark(storyId: string, signal?: AbortSignal): Promise<void> {
      return transport.request({
        operation: "bookmark.remove",
        path: `/api/bookmarks/${positiveId(storyId, "storyId")}`,
        method: "DELETE",
        signal,
      });
    },
    storyOpinions(storyId: string, input: PageInput & { position?: PositionValue | null } = {}) {
      return transport.request({
        operation: "opinions.read",
        path: pagePath(`${storyPath(storyId)}/opinions`, input),
        signal: input.signal,
        decode: decodeOpinionPage,
      });
    },
    publishOpinion(
      storyId: string,
      input: ReplyWrite & { position: PositionValue },
      signal?: AbortSignal,
    ) {
      return transport.request({
        operation: "opinion.publish",
        path: `${storyPath(storyId)}/opinions`,
        method: "POST",
        body: {
          client_request_id: input.client_request_id,
          position: input.position,
          body: input.body,
        },
        signal,
        decode: decodeOpinion,
      });
    },
    participation(storyId: string, signal?: AbortSignal) {
      return transport.request({
        operation: "participation.read",
        path: `${storyPath(storyId)}/participation`,
        signal,
        decode: decodeParticipation,
      });
    },
    opinion(opinionId: string, signal?: AbortSignal) {
      return transport.request({
        operation: "opinion.read",
        path: opinionPath(opinionId),
        signal,
        decode: decodeOpinion,
      });
    },
    editOpinion(
      opinionId: string,
      input: ReplyEdit & { position: PositionValue },
      signal?: AbortSignal,
    ) {
      return transport.request({
        operation: "opinion.edit",
        path: opinionPath(opinionId),
        method: "PATCH",
        body: {
          expected_revision: input.expected_revision,
          position: input.position,
          body: input.body,
        },
        signal,
        decode: decodeOpinion,
      });
    },
    deleteOpinion(opinionId: string, signal?: AbortSignal): Promise<void> {
      return transport.request({
        operation: "opinion.delete",
        path: opinionPath(opinionId),
        method: "DELETE",
        signal,
      });
    },
    replies(opinionId: string, input: PageInput = {}) {
      return transport.request({
        operation: "replies.read",
        path: pagePath(`${opinionPath(opinionId)}/replies`, input),
        signal: input.signal,
        decode: decodeReplyPage,
      });
    },
    createReply(opinionId: string, input: ReplyWrite, signal?: AbortSignal) {
      return transport.request({
        operation: "reply.create",
        path: `${opinionPath(opinionId)}/replies`,
        method: "POST",
        body: { client_request_id: input.client_request_id, body: input.body },
        signal,
        decode: decodeReply,
      });
    },
    editReply(replyId: string, input: ReplyEdit, signal?: AbortSignal) {
      return transport.request({
        operation: "reply.edit",
        path: replyPath(replyId),
        method: "PATCH",
        body: { expected_revision: input.expected_revision, body: input.body },
        signal,
        decode: decodeReply,
      });
    },
    deleteReply(replyId: string, signal?: AbortSignal): Promise<void> {
      return transport.request({
        operation: "reply.delete",
        path: replyPath(replyId),
        method: "DELETE",
        signal,
      });
    },
    setRepresentsMe(opinionId: string, signal?: AbortSignal) {
      return transport.request({
        operation: "represents_me.set",
        path: `${opinionPath(opinionId)}/represents-me`,
        method: "PUT",
        body: {},
        signal,
        decode: decodeRepresentsMeResult,
      });
    },
    clearRepresentsMe(opinionId: string, signal?: AbortSignal) {
      return transport.request({
        operation: "represents_me.clear",
        path: `${opinionPath(opinionId)}/represents-me`,
        method: "DELETE",
        signal,
        decode: decodeRepresentsMeResult,
      });
    },
    reportOpinion(opinionId: string, reason: ReportReason, signal?: AbortSignal) {
      return transport.request({
        operation: "opinion.report",
        path: `${opinionPath(opinionId)}/report`,
        method: "PUT",
        body: { reason },
        signal,
        decode: decodeReportResult,
      });
    },
    reportReply(replyId: string, reason: ReportReason, signal?: AbortSignal) {
      return transport.request({
        operation: "reply.report",
        path: `${replyPath(replyId)}/report`,
        method: "PUT",
        body: { reason },
        signal,
        decode: decodeReportResult,
      });
    },
    pulse(storyId: string, signal?: AbortSignal) {
      return transport.request({
        operation: "pulse.read",
        path: `${storyPath(storyId)}/pulse`,
        signal,
        decode: decodePulse,
      });
    },
    perspective(perspectiveId: string, signal?: AbortSignal) {
      return transport.request({
        operation: "perspective.read",
        path: perspectivePath(perspectiveId),
        signal,
        decode: decodePerspective,
      });
    },
    perspectiveMembers(perspectiveId: string, input: PageInput = {}) {
      return transport.request({
        operation: "perspective.members.read",
        path: pagePath(`${perspectivePath(perspectiveId)}/opinions`, input),
        signal: input.signal,
        decode: decodePerspectiveMemberPage,
      });
    },
    updateDisplayName(displayName: string, signal?: AbortSignal) {
      return transport.request({
        operation: "profile.update",
        path: "/api/auth/me",
        method: "PATCH",
        body: { display_name: displayName },
        signal,
        decode: decodeSessionAccount,
      });
    },
    reportFeedImpressions(
      events: FeedImpressionEvent[],
      signal?: AbortSignal,
    ): Promise<FeedImpressionResponse> {
      return transport.request({
        operation: "feed_impressions.deliver",
        path: "/api/feed-impressions",
        method: "POST",
        body: { events },
        signal,
        decode: decodeFeedImpressionResponse,
      });
    },
    forYou(input: PageInput = {}): Promise<ForYouPage> {
      return transport.request({
        operation: "for_you.read",
        path: pagePath("/api/feed/for-you", input),
        signal: input.signal,
        decode: decodeForYouPage,
      });
    },
    recommendationPreferences(signal?: AbortSignal): Promise<RecommendationPreferences> {
      return transport.request({
        operation: "preferences.read",
        path: "/api/recommendation/preferences",
        signal,
        decode: decodeRecommendationPreferences,
      });
    },
    updateRecommendationPreferences(
      { state, areas, notice_version }: RecommendationPreferencesUpdate,
      signal?: AbortSignal,
    ): Promise<RecommendationPreferences> {
      return transport.request({
        operation: "preferences.update",
        path: "/api/recommendation/preferences",
        method: "PATCH",
        // Named fields only: the server rejects any other one.
        body: { state, areas, notice_version },
        signal,
        decode: decodeRecommendationPreferences,
      });
    },
    resetRecommendation(signal?: AbortSignal): Promise<RecommendationPreferences> {
      return transport.request({
        operation: "recommendation.reset",
        path: "/api/recommendation/reset",
        method: "POST",
        signal,
        decode: decodeRecommendationPreferences,
      });
    },
    dismissStory(storyId: string, signal?: AbortSignal): Promise<DismissalResult> {
      return transport.request({
        operation: "dismissal.save",
        path: dismissalPath(storyId),
        method: "PUT",
        signal,
        decode: decodeDismissalResult,
      });
    },
    undoDismissal(storyId: string, signal?: AbortSignal): Promise<void> {
      return transport.request({
        operation: "dismissal.remove",
        path: dismissalPath(storyId),
        method: "DELETE",
        signal,
      });
    },
    reportReadingEvents(
      events: ReadingEvent[],
      signal?: AbortSignal,
    ): Promise<ReadingEventsResponse> {
      return transport.request({
        operation: "reading_events.deliver",
        path: "/api/reading-events",
        method: "POST",
        body: { events },
        signal,
        decode: decodeReadingEventsResponse,
      });
    },
  };
}

export type MobileApi = ReturnType<typeof createMobileApi>;
