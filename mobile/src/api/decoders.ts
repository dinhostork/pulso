import type { SessionAccount } from "@/session/types";

import { DecodeError } from "./errors";
import { isProductId } from "./ids";
import { isSafePublisherUrl } from "./urlSafety";
import {
  INTEREST_AREAS,
  REPORT_REASONS,
  type BookmarkResult,
  type DismissalResult,
  type ForYouCard,
  type ForYouPage,
  type ReadingEventsResponse,
  type RecommendationPreferences,
  type StoryRecommendation,
  type Opinion,
  type OpinionPage,
  type OpinionViewer,
  type Participation,
  type PerspectiveDetail,
  type PerspectiveMemberPage,
  type PerspectiveRef,
  type PerspectiveSummary,
  type PublishedOpinion,
  type Pulse,
  type PulseEntry,
  type PulsePositionGroup,
  type Reply,
  type ReplyPage,
  type ReportResult,
  type RepresentsMeResult,
  type StoryContentState,
  type Entity,
  type FeedImpressionResponse,
  type FeedPage,
  type Page,
  type SavedEntry,
  type SourceArticle,
  type StoryCard,
  type StoryDetail,
  type StoryElement,
  type Topic,
} from "./types";

type JsonObject = Record<string, unknown>;
type Decoder<T> = (value: unknown, path: string) => T;

const CONTENT_STATES = new Set<StoryContentState>(["CURRENT", "UPDATING", "PREPARING"]);
const ELEMENT_KINDS = new Set(["TITLE", "SUMMARY", "CONTEXT"] as const);
const ENTITY_KINDS = new Set(["PERSON", "ORGANIZATION", "PLACE", "OTHER"] as const);

function object(value: unknown, path: string): JsonObject {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    throw new DecodeError(path, "expected an object");
  }
  return value as JsonObject;
}

function string(value: unknown, path: string): string {
  if (typeof value !== "string") throw new DecodeError(path, "expected a string");
  return value;
}

function nonemptyString(value: unknown, path: string): string {
  const decoded = string(value, path);
  if (!decoded) throw new DecodeError(path, "must not be empty");
  return decoded;
}

function id(value: unknown, path: string): string {
  const decoded = string(value, path);
  if (!isProductId(decoded)) throw new DecodeError(path, "expected a decimal-string ID");
  return decoded;
}

function nullable<T>(value: unknown, path: string, decode: Decoder<T>): T | null {
  return value === null ? null : decode(value, path);
}

function integer(value: unknown, path: string): number {
  if (typeof value !== "number" || !Number.isSafeInteger(value) || value < 0) {
    throw new DecodeError(path, "expected a nonnegative safe integer");
  }
  return value;
}

function boolean(value: unknown, path: string): boolean {
  if (typeof value !== "boolean") throw new DecodeError(path, "expected a boolean");
  return value;
}

function timestamp(value: unknown, path: string): string {
  const decoded = string(value, path);
  if (!/^\d{4}-\d{2}-\d{2}T/.test(decoded) || !Number.isFinite(Date.parse(decoded))) {
    throw new DecodeError(path, "expected an ISO-8601 timestamp");
  }
  return decoded;
}

function array<T>(value: unknown, path: string, decode: Decoder<T>, maximum = 50): T[] {
  if (!Array.isArray(value)) throw new DecodeError(path, "expected an array");
  if (value.length > maximum) throw new DecodeError(path, `exceeds maximum length ${maximum}`);
  return value.map((item, index) => decode(item, `${path}[${index}]`));
}

function enumValue<T extends string>(value: unknown, path: string, allowed: ReadonlySet<T>): T {
  const decoded = string(value, path) as T;
  if (!allowed.has(decoded)) throw new DecodeError(path, "has an unsupported value");
  return decoded;
}

function relativeApiPath(value: unknown, path: string): string {
  const decoded = string(value, path);
  if (!decoded.startsWith("/api/") || decoded.startsWith("//") || /[\u0000-\u001f]/.test(decoded)) {
    throw new DecodeError(path, "expected an approved relative API path");
  }
  return decoded;
}

function externalHttpUrl(value: unknown, path: string): string {
  const decoded = string(value, path);
  if (!isSafePublisherUrl(decoded)) {
    throw new DecodeError(path, "expected a credential-free public HTTP(S) URL");
  }
  return decoded;
}

function decodeElement(value: unknown, path = "element"): StoryElement {
  const row = object(value, path);
  const decoded = {
    id: id(row.id, `${path}.id`),
    kind: enumValue(row.kind, `${path}.kind`, ELEMENT_KINDS),
    position: integer(row.position, `${path}.position`),
    text: nonemptyString(row.text, `${path}.text`),
    article_ids: array(row.article_ids, `${path}.article_ids`, id, 50),
  };
  if (decoded.article_ids.length === 0) {
    throw new DecodeError(`${path}.article_ids`, "must contain citation provenance");
  }
  return decoded;
}

function decodeTopic(value: unknown, path = "topic"): Topic {
  const row = object(value, path);
  return {
    slug: nonemptyString(row.slug, `${path}.slug`),
    label: nonemptyString(row.label, `${path}.label`),
  };
}

function decodeEntity(value: unknown, path = "entity"): Entity {
  const row = object(value, path);
  return {
    kind: enumValue(row.kind, `${path}.kind`, ENTITY_KINDS),
    display_name: nonemptyString(row.display_name, `${path}.display_name`),
  };
}

export function decodeSourceArticle(value: unknown, path = "source_article"): SourceArticle {
  const row = object(value, path);
  const source = object(row.source, `${path}.source`);
  return {
    id: id(row.id, `${path}.id`),
    title: nonemptyString(row.title, `${path}.title`),
    canonical_url: nullable(row.canonical_url, `${path}.canonical_url`, externalHttpUrl),
    source: {
      id: id(source.id, `${path}.source.id`),
      name: nonemptyString(source.name, `${path}.source.name`),
      slug: nonemptyString(source.slug, `${path}.source.slug`),
    },
    published_at: nullable(row.published_at, `${path}.published_at`, timestamp),
    first_seen_at: timestamp(row.first_seen_at, `${path}.first_seen_at`),
    byline: nullable(row.byline, `${path}.byline`, string),
    duplicate_of_id: nullable(row.duplicate_of_id, `${path}.duplicate_of_id`, id),
    is_current_member: boolean(row.is_current_member, `${path}.is_current_member`),
  };
}

function storyBase(value: unknown, path: string): StoryCard {
  const row = object(value, path);
  const viewer = object(row.viewer, `${path}.viewer`);
  const decoded: StoryCard = {
    id: id(row.id, `${path}.id`),
    language: nonemptyString(row.language, `${path}.language`),
    created_at: timestamp(row.created_at, `${path}.created_at`),
    first_published_at: nullable(row.first_published_at, `${path}.first_published_at`, timestamp),
    last_published_at: nullable(row.last_published_at, `${path}.last_published_at`, timestamp),
    content_state: enumValue(row.content_state, `${path}.content_state`, CONTENT_STATES),
    synthesis_id: nullable(row.synthesis_id, `${path}.synthesis_id`, id),
    synthesized_at: nullable(row.synthesized_at, `${path}.synthesized_at`, timestamp),
    title: nonemptyString(row.title, `${path}.title`),
    elements: array(row.elements, `${path}.elements`, decodeElement, 20),
    topics: array(row.topics, `${path}.topics`, decodeTopic, 8),
    article_count: integer(row.article_count, `${path}.article_count`),
    source_count: integer(row.source_count, `${path}.source_count`),
    viewer: { bookmarked: boolean(viewer.bookmarked, `${path}.viewer.bookmarked`) },
  };
  const order = { TITLE: 0, SUMMARY: 1, CONTEXT: 2 } as const;
  let previousOrder = -1;
  const positions = new Map<string, number>();
  for (const element of decoded.elements) {
    const currentOrder = order[element.kind];
    const expectedPosition = positions.get(element.kind) ?? 0;
    if (currentOrder < previousOrder || element.position !== expectedPosition) {
      throw new DecodeError(`${path}.elements`, "are not in deterministic kind/position order");
    }
    previousOrder = currentOrder;
    positions.set(element.kind, expectedPosition + 1);
  }
  if (decoded.content_state === "PREPARING") {
    if (
      decoded.synthesis_id !== null ||
      decoded.synthesized_at !== null ||
      decoded.elements.length !== 0
    ) {
      throw new DecodeError(path, "PREPARING must not contain synthesis data");
    }
  } else {
    const titles = decoded.elements.filter((element) => element.kind === "TITLE");
    if (
      decoded.synthesis_id === null ||
      decoded.synthesized_at === null ||
      titles.length !== 1 ||
      titles[0].text !== decoded.title
    ) {
      throw new DecodeError(path, "published content requires one matching cited title");
    }
  }
  return decoded;
}

export function decodeStoryCard(value: unknown, path = "story"): StoryCard {
  return storyBase(value, path);
}

export function decodeStoryDetail(value: unknown, path = "story"): StoryDetail {
  const row = object(value, path);
  const citations = object(row.citations, `${path}.citations`);
  const decodedCitations: Record<string, SourceArticle> = {};
  for (const [articleId, citation] of Object.entries(citations)) {
    if (!isProductId(articleId)) throw new DecodeError(`${path}.citations`, "has a non-ID key");
    const decoded = decodeSourceArticle(citation, `${path}.citations.${articleId}`);
    if (decoded.id !== articleId)
      throw new DecodeError(`${path}.citations.${articleId}.id`, "does not match its key");
    decodedCitations[articleId] = decoded;
  }
  const base = storyBase(row, path);
  const citedIds = new Set(base.elements.flatMap((element) => element.article_ids));
  if (
    citedIds.size !== Object.keys(decodedCitations).length ||
    [...citedIds].some((articleId) => !(articleId in decodedCitations))
  ) {
    throw new DecodeError(`${path}.citations`, "must exactly cover returned element citations");
  }
  return {
    ...base,
    entities: array(row.entities, `${path}.entities`, decodeEntity, 20),
    current_article_count: integer(row.current_article_count, `${path}.current_article_count`),
    current_source_count: integer(row.current_source_count, `${path}.current_source_count`),
    citations: decodedCitations,
    sources_path: relativeApiPath(row.sources_path, `${path}.sources_path`),
  };
}

function page<T>(value: unknown, path: string, decode: Decoder<T>): Page<T> {
  const row = object(value, path);
  return {
    results: array(row.results, `${path}.results`, decode, 50),
    next_cursor: nullable(row.next_cursor, `${path}.next_cursor`, string),
  };
}

export function decodeFeedPage(value: unknown, path = "feed"): FeedPage {
  const row = object(value, path);
  const decoded = page(row, path, decodeStoryCard);
  if (row.ordering !== "story_created_desc_v1") {
    throw new DecodeError(`${path}.ordering`, "has an unsupported value");
  }
  return { ...decoded, ordering: "story_created_desc_v1" };
}

export function decodeSourcePage(value: unknown, path = "sources"): Page<SourceArticle> {
  return page(value, path, decodeSourceArticle);
}

export function decodeBookmarkResult(value: unknown, path = "bookmark"): BookmarkResult {
  const row = object(value, path);
  if (row.bookmarked !== true) throw new DecodeError(`${path}.bookmarked`, "expected true");
  return {
    story_id: id(row.story_id, `${path}.story_id`),
    bookmarked: true,
    saved_at: timestamp(row.saved_at, `${path}.saved_at`),
  };
}

function decodeSavedEntry(value: unknown, path = "saved_entry"): SavedEntry {
  const row = object(value, path);
  const base = {
    story_id: id(row.story_id, `${path}.story_id`),
    saved_at: timestamp(row.saved_at, `${path}.saved_at`),
  };
  if (row.availability === "UNAVAILABLE") return { ...base, availability: "UNAVAILABLE" };
  if (row.availability === "AVAILABLE") {
    const story = decodeStoryCard(row.story, `${path}.story`);
    if (story.id !== base.story_id) {
      throw new DecodeError(`${path}.story.id`, "does not match story_id");
    }
    return { ...base, availability: "AVAILABLE", story };
  }
  throw new DecodeError(`${path}.availability`, "has an unsupported value");
}

export function decodeSavedPage(value: unknown, path = "bookmarks"): Page<SavedEntry> {
  return page(value, path, decodeSavedEntry);
}

export function decodeFeedImpressionResponse(
  value: unknown,
  path = "feed_impressions",
): FeedImpressionResponse {
  const row = object(value, path);
  return {
    results: array(
      row.results,
      `${path}.results`,
      (item, itemPath) => {
        const result = object(item, itemPath);
        const outcome = enumValue(
          result.outcome,
          `${itemPath}.outcome`,
          new Set(["accepted", "duplicate", "rejected"] as const),
        );
        return {
          event_id: nonemptyString(result.event_id, `${itemPath}.event_id`),
          outcome,
          code: nullable(result.code, `${itemPath}.code`, string),
        };
      },
      20,
    ),
  };
}

const DISCUSSION_STATES = new Set(["PUBLISHED", "REMOVED", "DELETED"] as const);
const POSITIONS = new Set(["SUPPORT", "OPPOSE", "PARTIAL", "UNDECIDED"] as const);
const BLOCKED_REASONS = new Set([
  "story_unavailable",
  "display_name_required",
  "opinion_exists",
  "opinion_removed",
] as const);

function revision(value: unknown, path: string): number {
  const n = integer(value, path);
  if (n < 1) throw new DecodeError(path, "expected a positive revision");
  return n;
}

function mustBeNull(value: unknown, path: string): null {
  if (value !== null) throw new DecodeError(path, "expected null");
  return null;
}

function discussionAuthor(value: unknown, path: string) {
  const author = object(value, path);
  return { display_name: nullable(author.display_name, `${path}.display_name`, nonemptyString) };
}

function opinionViewer(value: unknown, path: string): OpinionViewer {
  const viewer = object(value, path);
  return {
    is_author: boolean(viewer.is_author, `${path}.is_author`),
    represents_me: boolean(viewer.represents_me, `${path}.represents_me`),
    represents_me_outdated: boolean(
      viewer.represents_me_outdated,
      `${path}.represents_me_outdated`,
    ),
    reported: boolean(viewer.reported, `${path}.reported`),
  };
}

export function decodeOpinion(value: unknown, path = "opinion"): Opinion {
  const row = object(value, path);
  const state = enumValue(row.state, `${path}.state`, DISCUSSION_STATES);
  const base = {
    id: id(row.id, `${path}.id`),
    story_id: id(row.story_id, `${path}.story_id`),
    created_at: timestamp(row.created_at, `${path}.created_at`),
    edited_at: nullable(row.edited_at, `${path}.edited_at`, timestamp),
    reply_count: integer(row.reply_count, `${path}.reply_count`),
    viewer: opinionViewer(row.viewer, `${path}.viewer`),
  };
  if (state === "PUBLISHED") {
    return {
      ...base,
      state,
      author: discussionAuthor(row.author, `${path}.author`),
      position: enumValue(row.position, `${path}.position`, POSITIONS),
      body: nonemptyString(row.body, `${path}.body`),
      revision: revision(row.revision, `${path}.revision`),
      represents_count: integer(row.represents_count, `${path}.represents_count`),
    };
  }
  return {
    ...base,
    state,
    author: mustBeNull(row.author, `${path}.author`),
    position: mustBeNull(row.position, `${path}.position`),
    body: mustBeNull(row.body, `${path}.body`),
    revision: mustBeNull(row.revision, `${path}.revision`),
    represents_count: mustBeNull(row.represents_count, `${path}.represents_count`),
  };
}

export function decodeReply(value: unknown, path = "reply"): Reply {
  const row = object(value, path);
  const viewer = object(row.viewer, `${path}.viewer`);
  const state = enumValue(row.state, `${path}.state`, DISCUSSION_STATES);
  const body = string(row.body, `${path}.body`);
  if ((state === "DELETED") !== (body === "")) {
    throw new DecodeError(`${path}.body`, "does not match the reply state");
  }
  const isAuthor = boolean(viewer.is_author, `${path}.viewer.is_author`);
  const requestId = viewer.client_request_id;
  if (
    requestId !== undefined &&
    (!isAuthor ||
      typeof requestId !== "string" ||
      !/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(requestId))
  ) {
    throw new DecodeError(`${path}.viewer.client_request_id`, "expected an author-only UUID");
  }
  return {
    id: id(row.id, `${path}.id`),
    opinion_id: id(row.opinion_id, `${path}.opinion_id`),
    state,
    author: discussionAuthor(row.author, `${path}.author`),
    body,
    created_at: timestamp(row.created_at, `${path}.created_at`),
    edited_at: nullable(row.edited_at, `${path}.edited_at`, timestamp),
    revision: revision(row.revision, `${path}.revision`),
    viewer: {
      is_author: isAuthor,
      ...(requestId === undefined ? {} : { client_request_id: requestId }),
      reported: boolean(viewer.reported, `${path}.viewer.reported`),
    },
  };
}

export function decodeOpinionPage(value: unknown, path = "opinions"): OpinionPage {
  const row = object(value, path);
  return {
    ...page(value, path, decodeOpinion),
    ordering: enumValue(row.ordering, `${path}.ordering`, new Set(["opinion_created_desc_v1"])),
  };
}

export function decodeReplyPage(value: unknown, path = "replies"): ReplyPage {
  const row = object(value, path);
  return {
    ...page(value, path, (item, itemPath) => {
      const decoded = decodeReply(item, itemPath);
      if (decoded.state !== "PUBLISHED")
        throw new DecodeError(`${itemPath}.state`, "only published replies are visible");
      return decoded;
    }),
    ordering: enumValue(row.ordering, `${path}.ordering`, new Set(["reply_created_asc_v1"])),
  };
}

function participationOpinion(value: unknown, path: string): NonNullable<Participation["opinion"]> {
  const row = object(value, path);
  if (row.state === "REMOVED") {
    const body = nonemptyString(row.body, `${path}.body`);
    const moderation = object(row.moderation, `${path}.moderation`);
    const tombstone = decodeOpinion({ ...row, body: null }, path);
    if (tombstone.state !== "REMOVED") throw new DecodeError(`${path}.state`, "expected removed");
    return {
      ...tombstone,
      state: "REMOVED",
      body,
      moderation: {
        reason: nullable(moderation.reason, `${path}.moderation.reason`, string),
        removed_at: timestamp(moderation.removed_at, `${path}.moderation.removed_at`),
      },
    };
  }
  return decodeOpinion(value, path);
}

export function decodeParticipation(value: unknown, path = "participation"): Participation {
  const row = object(value, path);
  return {
    story_id: id(row.story_id, `${path}.story_id`),
    story_available: boolean(row.story_available, `${path}.story_available`),
    can_publish: boolean(row.can_publish, `${path}.can_publish`),
    blocked_reason: nullable(row.blocked_reason, `${path}.blocked_reason`, (reason, field) =>
      enumValue(reason, field, BLOCKED_REASONS),
    ),
    position: nullable(row.position, `${path}.position`, (pos, field) =>
      enumValue(pos, field, POSITIONS),
    ),
    opinion: nullable(row.opinion, `${path}.opinion`, participationOpinion),
  };
}

export function decodeRepresentsMeResult(
  value: unknown,
  path = "representation",
): RepresentsMeResult {
  const row = object(value, path);
  return {
    opinion_id: id(row.opinion_id, `${path}.opinion_id`),
    represents_me: boolean(row.represents_me, `${path}.represents_me`),
    represents_count: integer(row.represents_count, `${path}.represents_count`),
  };
}

export function decodeReportResult(value: unknown, path = "report"): ReportResult {
  const row = object(value, path);
  const target = object(row.target, `${path}.target`);
  if (row.reported !== true) throw new DecodeError(`${path}.reported`, "expected true");
  return {
    target: {
      kind: enumValue(target.kind, `${path}.target.kind`, new Set(["opinion", "reply"])),
      id: id(target.id, `${path}.target.id`),
    },
    reported: true,
    reason: enumValue(row.reason, `${path}.reason`, new Set(REPORT_REASONS)),
  };
}

export function decodeSessionAccount(value: unknown, path = "me"): SessionAccount {
  const row = object(value, path);
  // The existing /me endpoint also returns a safe numeric ID on older backends.
  const rawId =
    typeof row.id === "number" && Number.isSafeInteger(row.id) ? String(row.id) : row.id;
  return {
    id: id(rawId, `${path}.id`),
    username: nonemptyString(row.username, `${path}.username`),
    display_name:
      row.display_name === undefined
        ? null
        : nullable(row.display_name, `${path}.display_name`, nonemptyString),
  };
}

// --- Opinion Engine (#89) -----------------------------------------------------

const PULSE_ORDER = ["SUPPORT", "OPPOSE", "PARTIAL", "UNDECIDED"] as const;
const PERSPECTIVES_STATES = new Set(["CURRENT", "UPDATING"] as const);
const LABEL_KINDS = new Set(["SYSTEM_KEY_TERMS"] as const);
const MAX_LABEL_TERMS = 4;
const MAX_REPRESENTATIVES = 3;

function inFixedOrder<T extends { position: string }>(entries: T[], path: string): T[] {
  if (
    entries.length !== PULSE_ORDER.length ||
    entries.some((entry, index) => entry.position !== PULSE_ORDER[index])
  ) {
    throw new DecodeError(path, "expected the four positions in fixed order");
  }
  return entries;
}

function publishedOpinion(value: unknown, path: string): PublishedOpinion {
  const decoded = decodeOpinion(value, path);
  if (decoded.state !== "PUBLISHED")
    throw new DecodeError(`${path}.state`, "only eligible published Opinions are visible");
  return decoded;
}

function perspectiveRefFields(row: JsonObject, path: string): PerspectiveRef {
  return {
    id: id(row.id, `${path}.id`),
    position: enumValue(row.position, `${path}.position`, POSITIONS),
    label_terms: array(row.label_terms, `${path}.label_terms`, nonemptyString, MAX_LABEL_TERMS),
    label_kind: enumValue(row.label_kind, `${path}.label_kind`, LABEL_KINDS),
    member_count: integer(row.member_count, `${path}.member_count`),
    has_counterpoint: boolean(row.has_counterpoint, `${path}.has_counterpoint`),
  };
}

function perspectiveRef(value: unknown, path: string): PerspectiveRef {
  const row = object(value, path);
  if ("representative" in row)
    throw new DecodeError(`${path}.representative`, "is not part of a counterpoint reference");
  return perspectiveRefFields(row, path);
}

function perspectiveSummary(value: unknown, path: string): PerspectiveSummary {
  const row = object(value, path);
  return {
    ...perspectiveRefFields(row, path),
    representative: nullable(row.representative, `${path}.representative`, publishedOpinion),
  };
}

function pulseEntry(value: unknown, path: string): PulseEntry {
  const row = object(value, path);
  const percent = nullable(row.percent, `${path}.percent`, integer);
  if (percent !== null && percent > 100) throw new DecodeError(`${path}.percent`, "exceeds 100");
  return {
    position: enumValue(row.position, `${path}.position`, POSITIONS),
    count: integer(row.count, `${path}.count`),
    percent,
  };
}

function pulseGroup(value: unknown, path: string): PulsePositionGroup {
  const row = object(value, path);
  const position = enumValue(row.position, `${path}.position`, POSITIONS);
  const items = array(row.items, `${path}.items`, perspectiveSummary);
  items.forEach((item, index) => {
    if (item.position !== position)
      throw new DecodeError(`${path}.items[${index}].position`, "differs from its group");
  });
  return {
    position,
    items,
    more_count: integer(row.more_count, `${path}.more_count`),
    unassigned_count: integer(row.unassigned_count, `${path}.unassigned_count`),
  };
}

export function decodePulse(value: unknown, path = "pulse"): Pulse {
  const row = object(value, path);
  const participantCount = integer(row.participant_count, `${path}.participant_count`);
  const shown = boolean(row.percentages_shown, `${path}.percentages_shown`);
  const distribution = inFixedOrder(
    array(row.distribution, `${path}.distribution`, pulseEntry),
    `${path}.distribution`,
  );
  if (distribution.reduce((sum, entry) => sum + entry.count, 0) !== participantCount)
    throw new DecodeError(`${path}.distribution`, "counts do not add up to participant_count");
  const percents = distribution.map((entry) => entry.percent);
  const consistent = shown
    ? participantCount > 0 &&
      percents.every((percent) => percent !== null) &&
      percents.reduce<number>((sum, percent) => sum + (percent ?? 0), 0) === 100
    : percents.every((percent) => percent === null);
  if (!consistent)
    throw new DecodeError(`${path}.distribution`, "percentages contradict percentages_shown");
  const perspectives = object(row.perspectives, `${path}.perspectives`);
  const viewer = object(row.viewer, `${path}.viewer`);
  return {
    story_id: id(row.story_id, `${path}.story_id`),
    participant_count: participantCount,
    percentages_shown: shown,
    distribution,
    perspectives: {
      state: enumValue(perspectives.state, `${path}.perspectives.state`, PERSPECTIVES_STATES),
      generated_at: nullable(
        perspectives.generated_at,
        `${path}.perspectives.generated_at`,
        timestamp,
      ),
      by_position: inFixedOrder(
        array(perspectives.by_position, `${path}.perspectives.by_position`, pulseGroup),
        `${path}.perspectives.by_position`,
      ),
    },
    viewer: {
      position: nullable(viewer.position, `${path}.viewer.position`, (pos, field) =>
        enumValue(pos, field, POSITIONS),
      ),
      perspective_id: nullable(viewer.perspective_id, `${path}.viewer.perspective_id`, id),
    },
  };
}

export function decodePerspective(value: unknown, path = "perspective"): PerspectiveDetail {
  const row = object(value, path);
  const viewer = object(row.viewer, `${path}.viewer`);
  const fields = perspectiveRefFields({ ...row, has_counterpoint: false }, path);
  return {
    id: fields.id,
    story_id: id(row.story_id, `${path}.story_id`),
    position: fields.position,
    label_terms: fields.label_terms,
    label_kind: fields.label_kind,
    member_count: fields.member_count,
    representatives: array(
      row.representatives,
      `${path}.representatives`,
      publishedOpinion,
      MAX_REPRESENTATIVES,
    ),
    counterpoint: nullable(row.counterpoint, `${path}.counterpoint`, perspectiveRef),
    counterpoint_of: array(
      row.counterpoint_of,
      `${path}.counterpoint_of`,
      perspectiveRef,
      MAX_REPRESENTATIVES,
    ),
    state: enumValue(row.state, `${path}.state`, PERSPECTIVES_STATES),
    generated_at: nullable(row.generated_at, `${path}.generated_at`, timestamp),
    viewer: { is_member: boolean(viewer.is_member, `${path}.viewer.is_member`) },
  };
}

export function decodePerspectiveMemberPage(
  value: unknown,
  path = "perspective_members",
): PerspectiveMemberPage {
  const row = object(value, path);
  return {
    ...page(value, path, publishedOpinion),
    ordering: enumValue(
      row.ordering,
      `${path}.ordering`,
      new Set(["perspective_similarity_desc_v1"] as const),
    ),
  };
}

// --- Recommendation (#130) --------------------------------------------------

const AREAS = new Set(INTEREST_AREAS);
const REASONS = new Set([
  "INTEREST_AREA",
  "SIMILAR_TO_SAVED",
  "SIMILAR_TO_DISCUSSED",
  "SIMILAR_TO_READ",
  "RECENT",
  "EXPLORATION",
] as const);
const PREFERENCE_STATES = new Set(["ACTIVE", "PAUSED"] as const);

function decodeRecommendation(value: unknown, path: string): StoryRecommendation {
  const row = object(value, path);
  const reason = enumValue(row.reason, `${path}.reason`, REASONS);
  const area = nullable(row.area, `${path}.area`, (item, itemPath) =>
    enumValue(item, itemPath, AREAS),
  );
  if (reason === "INTEREST_AREA") {
    if (area === null) throw new DecodeError(`${path}.area`, "is required for INTEREST_AREA");
    return { reason, area };
  }
  if (area !== null) throw new DecodeError(`${path}.area`, `must be null for ${reason}`);
  return { reason, area };
}

function decodeForYouCard(value: unknown, path: string): ForYouCard {
  const row = object(value, path);
  return {
    ...decodeStoryCard(row, path),
    recommendation: nullable(row.recommendation, `${path}.recommendation`, decodeRecommendation),
  };
}

export function decodeForYouPage(value: unknown, path = "for_you"): ForYouPage {
  const row = object(value, path);
  const decoded = page(row, path, decodeForYouCard);
  if (row.ordering !== "for_you_v1") {
    throw new DecodeError(`${path}.ordering`, "has an unsupported value");
  }
  const personalized = boolean(row.personalized, `${path}.personalized`);
  decoded.results.forEach((card, index) => {
    if ((card.recommendation !== null) !== personalized) {
      throw new DecodeError(
        `${path}.results[${index}].recommendation`,
        personalized ? "is required on a personalized page" : "must be null without signals",
      );
    }
  });
  return { ...decoded, ordering: "for_you_v1", personalized };
}

function areas(value: unknown, path: string) {
  const decoded = array(
    value,
    path,
    (item, itemPath) => enumValue(item, itemPath, AREAS),
    INTEREST_AREAS.length,
  );
  if (new Set(decoded).size !== decoded.length) throw new DecodeError(path, "repeats an area");
  return decoded;
}

export function decodeRecommendationPreferences(
  value: unknown,
  path = "preferences",
): RecommendationPreferences {
  const row = object(value, path);
  const decoded = {
    state: enumValue(row.state, `${path}.state`, PREFERENCE_STATES),
    areas: areas(row.areas, `${path}.areas`),
    notice_version: integer(row.notice_version, `${path}.notice_version`),
    notice_seen: boolean(row.notice_seen, `${path}.notice_seen`),
    available_areas: areas(row.available_areas, `${path}.available_areas`),
  };
  if (decoded.notice_version < 1) {
    throw new DecodeError(`${path}.notice_version`, "must be at least 1");
  }
  if (decoded.areas.some((area) => !decoded.available_areas.includes(area))) {
    throw new DecodeError(`${path}.areas`, "has an area that is not available");
  }
  return decoded;
}

export function decodeDismissalResult(value: unknown, path = "dismissal"): DismissalResult {
  const row = object(value, path);
  if (row.dismissed !== true) throw new DecodeError(`${path}.dismissed`, "expected true");
  return {
    story_id: id(row.story_id, `${path}.story_id`),
    dismissed: true,
    dismissed_at: timestamp(row.dismissed_at, `${path}.dismissed_at`),
  };
}

/** Reading events answer with the same per-event outcomes as impressions. */
export function decodeReadingEventsResponse(value: unknown): ReadingEventsResponse {
  return decodeFeedImpressionResponse(value, "reading_events");
}
