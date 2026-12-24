export type StoryContentState = "CURRENT" | "UPDATING" | "PREPARING";
export type ElementKind = "TITLE" | "SUMMARY" | "CONTEXT";

export interface ViewerMetadata {
  bookmarked: boolean;
}

export interface StoryElement {
  id: string;
  kind: ElementKind;
  position: number;
  text: string;
  article_ids: string[];
}

export interface Topic {
  slug: string;
  label: string;
}

export interface Entity {
  kind: "PERSON" | "ORGANIZATION" | "PLACE" | "OTHER";
  display_name: string;
}

export interface SourceIdentity {
  id: string;
  name: string;
  slug: string;
}

export interface SourceArticle {
  id: string;
  title: string;
  /** Null when the server withheld an unsafe stored link; the publication stays attributable. */
  canonical_url: string | null;
  source: SourceIdentity;
  published_at: string | null;
  first_seen_at: string;
  byline: string | null;
  duplicate_of_id: string | null;
  is_current_member: boolean;
}

export interface StoryCard {
  id: string;
  language: string;
  created_at: string;
  first_published_at: string | null;
  last_published_at: string | null;
  content_state: StoryContentState;
  synthesis_id: string | null;
  synthesized_at: string | null;
  title: string;
  elements: StoryElement[];
  topics: Topic[];
  article_count: number;
  source_count: number;
  viewer: ViewerMetadata;
}

export interface StoryDetail extends StoryCard {
  entities: Entity[];
  current_article_count: number;
  current_source_count: number;
  citations: Record<string, SourceArticle>;
  sources_path: string;
}

export interface Page<T> {
  results: T[];
  next_cursor: string | null;
}

export interface FeedPage extends Page<StoryCard> {
  ordering: "story_created_desc_v1";
}

export interface BookmarkResult {
  story_id: string;
  bookmarked: true;
  saved_at: string;
}

export interface SavedUnavailableEntry {
  story_id: string;
  saved_at: string;
  availability: "UNAVAILABLE";
}

export interface SavedAvailableEntry {
  story_id: string;
  saved_at: string;
  availability: "AVAILABLE";
  story: StoryCard;
}

export type SavedEntry = SavedAvailableEntry | SavedUnavailableEntry;

export type FeedSurface = "HOME_FEED" | "FOR_YOU_FEED";

export interface FeedImpressionEvent {
  event_id: string;
  story_id: string;
  feed_session_id: string;
  position: number;
  /** Latest reports `HOME_FEED`; For you reports `FOR_YOU_FEED`. */
  surface: FeedSurface;
  policy_version: 1;
  occurred_at: string;
}

export interface FeedImpressionOutcome {
  event_id: string;
  outcome: "accepted" | "duplicate" | "rejected";
  code: string | null;
}

export interface FeedImpressionResponse {
  results: FeedImpressionOutcome[];
}

export const POSITION_VALUES = ["SUPPORT", "OPPOSE", "PARTIAL", "UNDECIDED"] as const;
export type PositionValue = (typeof POSITION_VALUES)[number];
export type ContentState = "PUBLISHED" | "REMOVED" | "DELETED";
export const REPORT_REASONS = [
  "SPAM",
  "HARASSMENT",
  "HATE",
  "VIOLENCE",
  "SEXUAL_CONTENT",
  "PRIVATE_INFORMATION",
  "OTHER",
] as const;
export type ReportReason = (typeof REPORT_REASONS)[number];

export interface OpinionViewer {
  is_author: boolean;
  represents_me: boolean;
  represents_me_outdated: boolean;
  reported: boolean;
}

interface OpinionBase {
  id: string;
  story_id: string;
  created_at: string;
  edited_at: string | null;
  reply_count: number;
  viewer: OpinionViewer;
}

export interface PublishedOpinion extends OpinionBase {
  state: "PUBLISHED";
  author: { display_name: string | null };
  position: PositionValue;
  body: string;
  revision: number;
  represents_count: number;
}

export interface OpinionTombstone extends OpinionBase {
  state: "REMOVED" | "DELETED";
  author: null;
  position: null;
  body: null;
  revision: null;
  represents_count: null;
}

export type Opinion = PublishedOpinion | OpinionTombstone;

export interface PrivateRemovedOpinion extends Omit<OpinionTombstone, "state" | "body"> {
  state: "REMOVED";
  body: string;
  moderation: { reason: string | null; removed_at: string };
}

export interface Reply {
  id: string;
  opinion_id: string;
  state: ContentState;
  author: { display_name: string | null };
  body: string;
  created_at: string;
  edited_at: string | null;
  revision: number;
  viewer: Pick<OpinionViewer, "is_author" | "reported"> & {
    /** Private to the authenticated Reply author. Older servers may omit it. */
    client_request_id?: string;
  };
}

export interface Participation {
  story_id: string;
  story_available: boolean;
  can_publish: boolean;
  blocked_reason:
    null | "story_unavailable" | "display_name_required" | "opinion_exists" | "opinion_removed";
  position: PositionValue | null;
  opinion: Opinion | PrivateRemovedOpinion | null;
}

export interface OpinionPage extends Page<Opinion> {
  ordering: "opinion_created_desc_v1";
}

export interface ReplyPage extends Page<Reply> {
  ordering: "reply_created_asc_v1";
}

export interface RepresentsMeResult {
  opinion_id: string;
  represents_me: boolean;
  represents_count: number;
}

export interface ReportResult {
  target: { kind: "opinion" | "reply"; id: string };
  reported: true;
  reason: ReportReason;
}

// --- Opinion Engine (#89; docs/contracts/opinion-engine) --------------------

export type PerspectivesState = "CURRENT" | "UPDATING";
export type PerspectiveLabelKind = "SYSTEM_KEY_TERMS";

export interface PulseEntry {
  position: PositionValue;
  count: number;
  /** Largest-remainder integer; null below the small-sample threshold. */
  percent: number | null;
}

/** A Perspective reference: the counterpoint links of a Perspective detail. */
export interface PerspectiveRef {
  /** The stable lineage ID. */
  id: string;
  position: PositionValue;
  label_terms: string[];
  label_kind: PerspectiveLabelKind;
  member_count: number;
  has_counterpoint: boolean;
}

export interface PerspectiveSummary extends PerspectiveRef {
  representative: PublishedOpinion | null;
}

export interface PulsePositionGroup {
  position: PositionValue;
  items: PerspectiveSummary[];
  more_count: number;
  unassigned_count: number;
}

export interface Pulse {
  story_id: string;
  participant_count: number;
  percentages_shown: boolean;
  /** Always four entries in SUPPORT, OPPOSE, PARTIAL, UNDECIDED order. */
  distribution: PulseEntry[];
  perspectives: {
    state: PerspectivesState;
    generated_at: string | null;
    by_position: PulsePositionGroup[];
  };
  viewer: { position: PositionValue | null; perspective_id: string | null };
}

export interface PerspectiveDetail {
  id: string;
  story_id: string;
  position: PositionValue;
  label_terms: string[];
  label_kind: PerspectiveLabelKind;
  member_count: number;
  representatives: PublishedOpinion[];
  counterpoint: PerspectiveRef | null;
  counterpoint_of: PerspectiveRef[];
  state: PerspectivesState;
  generated_at: string | null;
  viewer: { is_member: boolean };
}

export interface PerspectiveMemberPage extends Page<PublishedOpinion> {
  ordering: "perspective_similarity_desc_v1";
}

// --- Recommendation (#130; docs/contracts/recommendation) -------------------

/** The areas a reader may choose, in the fixed order every client shows. */
export const INTEREST_AREAS = [
  "WORLD_POLITICS",
  "WAR_CONFLICT",
  "CRIME_JUSTICE",
  "BUSINESS_ECONOMY",
  "TECHNOLOGY",
  "SCIENCE_ENVIRONMENT",
  "HEALTH",
  "CULTURE_SPORT",
] as const;
export type InterestArea = (typeof INTEREST_AREAS)[number];

/** Why a card is there. Only `INTEREST_AREA` names an area, and it is one the reader chose. */
export type StoryRecommendation =
  | { reason: "INTEREST_AREA"; area: InterestArea }
  | {
      reason:
        "SIMILAR_TO_SAVED" | "SIMILAR_TO_DISCUSSED" | "SIMILAR_TO_READ" | "RECENT" | "EXPLORATION";
      area: null;
    };
export type RecommendationReason = StoryRecommendation["reason"];

export interface ForYouCard extends StoryCard {
  /** Null exactly when the page is not personalized. */
  recommendation: StoryRecommendation | null;
}

export interface ForYouPage extends Page<ForYouCard> {
  ordering: "for_you_v1";
  personalized: boolean;
}

export interface RecommendationPreferences {
  state: "ACTIVE" | "PAUSED";
  areas: InterestArea[];
  /** The current notice, and whether this account acknowledged that version. */
  notice_version: number;
  notice_seen: boolean;
  available_areas: InterestArea[];
}

/** Any subset; `areas` replaces the whole set and `notice_version` acknowledges the notice. */
export type RecommendationPreferencesUpdate = Partial<
  Pick<RecommendationPreferences, "state" | "areas" | "notice_version">
>;

export interface DismissalResult {
  story_id: string;
  dismissed: true;
  dismissed_at: string;
}

export type ReadingDurationBucket =
  "UNDER_10S" | "FROM_10_TO_30S" | "FROM_30_TO_120S" | "OVER_120S";

interface ReadingEventBase {
  event_id: string;
  story_id: string;
  reading_session_id: string;
  policy_version: 1;
  occurred_at: string;
}

/** Every field is always sent; the server rejects a missing or an extra one. */
export type ReadingEvent = ReadingEventBase &
  (
    | { kind: "STORY_OPENED"; duration_bucket: null; article_id: null }
    | { kind: "STORY_READ"; duration_bucket: ReadingDurationBucket; article_id: null }
    | { kind: "SOURCE_OPENED"; duration_bucket: null; article_id: string }
  );

export type ReadingEventsResponse = FeedImpressionResponse;
