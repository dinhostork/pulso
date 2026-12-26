import type { InterestArea, RecommendationReason, StoryRecommendation } from "@/api/types";

/**
 * The notice version this app has the text of. It must match the text below and
 * the server's `RECOMMENDATION_NOTICE_VERSION`. When the server requires another
 * version, the app cannot show that text, so it never acknowledges it.
 */
export const NOTICE_VERSION = 1;

/** The notice of docs/ux/README.md, "Phase 6 notice". A change in it needs a new version. */
export const NOTICE_INTRO =
  "For you orders Stories by what seems to interest you. It never changes what a Story says.";

export const NOTICE_SECTIONS: { title: string; items?: string[]; text?: string }[] = [
  {
    title: "What Pulso uses",
    items: [
      "the areas you choose;",
      "the Stories you save and the discussions you join;",
      'the Stories you mark "Not interested";',
      "the Stories you open;",
      "about how long you read them: under 10 seconds, 10 to 30 seconds, 30 seconds to 2 minutes, or longer;",
      "the sources you open;",
      "which For you cards appeared on your screen.",
    ],
  },
  {
    title: "What Pulso never uses to order your feed",
    items: [
      "your position or the text of your Opinions and replies;",
      'what you mark as "Represents me";',
      "how popular a Story is.",
    ],
  },
  {
    title: "How long it is kept",
    text: 'What you open and read, and which cards appeared, is deleted automatically after 30 days. "Not interested" is kept for 90 days. Latest also records which cards appeared, for 30 days, but that never changes your feed.',
  },
  {
    title: "You are in control",
    text: 'In Personalization you can pause or reset at any time. Pausing stops the recording of what you open and read, and stops its use, but keeps what is stored until it expires. Reset deletes your areas, your "Not interested" choices, what you opened and read, and the record of For you cards right away.',
  },
];

export const AREA_LABELS: Record<InterestArea, string> = {
  WORLD_POLITICS: "World politics",
  WAR_CONFLICT: "War and conflict",
  CRIME_JUSTICE: "Crime and justice",
  BUSINESS_ECONOMY: "Business and economy",
  TECHNOLOGY: "Technology",
  SCIENCE_ENVIRONMENT: "Science and environment",
  HEALTH: "Health",
  CULTURE_SPORT: "Culture and sport",
};

/** General on purpose: people nearby may see the screen. */
export const REASON_TEXT: Record<RecommendationReason, string> = {
  INTEREST_AREA: "Close to your interest in {area}",
  SIMILAR_TO_SAVED: "Similar to Stories you saved",
  SIMILAR_TO_DISCUSSED: "Similar to Stories you discussed",
  SIMILAR_TO_READ: "Similar to Stories you read",
  RECENT: "Recent",
  EXPLORATION: "Something different from your usual",
};

export function reasonText({ reason, area }: StoryRecommendation): string {
  return REASON_TEXT[reason].replace("{area}", area === null ? "" : AREA_LABELS[area]);
}

export const DISMISSED_TEXT = "You will see fewer Stories like this.";
export const NOT_DISMISSED_TEXT = "Pulso could not confirm “Not interested”. Try again.";
export const NOT_UNDONE_TEXT = "Pulso could not undo this. Try again.";
export const NO_SIGNALS_TEXT = "Choose areas or save Stories to make this feed yours.";
export const PAUSED_TEXT = "Personalization is paused.";
export const FOR_YOU_FAILED_TEXT = "For you could not be loaded.";
export const END_OF_SELECTION_TEXT = "You have reached the end of this selection.";
export const SELECTION_EXPIRED_TEXT = "This selection has expired. Refresh to get a new one.";

export const PAUSE_TEXT =
  'Pulso stops recording what you open and read, and stops using it. Pausing does not delete: what is already stored about your reading is deleted after 30 days. Your areas and "Not interested" choices stay.';
export const RESET_TEXT =
  'Deletes your areas, your "Not interested" choices, what you opened and read, and the record of For you cards now. Your saved Stories and Opinions stay, but earlier ones no longer shape your feed.';
export const RESET_WHILE_PAUSED_TEXT = "Personalization stays paused.";
export const UPDATE_APP_TEXT =
  "The notice about personalization has changed, and this version of the app cannot show it. Update Pulso to use For you. Until then, Pulso records nothing new about your reading.";
export const WRITE_FAILED_TEXT =
  "Pulso could not confirm the change. Check your connection and try again.";

/** The attribution the data licences require (docs/licenses/deskdrop.md). */
export const DATA_LICENCES_TEXT =
  "For you uses weights learned from “Articles sharing and reading from CI&T Deskdrop”, a public dataset made available under the Database Contents License (DbCL) 1.0 and the Open Database License (ODbL) 1.0. What you do in Pulso does not train them.";
export const DATA_LICENCE_LINKS = [
  {
    label: "See the dataset",
    url: "https://www.kaggle.com/datasets/gspmoreira/articles-sharing-reading-from-cit-deskdrop",
  },
  { label: "Read the DbCL 1.0", url: "https://opendatacommons.org/licenses/dbcl/1-0/" },
  { label: "Read the ODbL 1.0", url: "https://opendatacommons.org/licenses/odbl/1-0/" },
] as const;
export const LINK_FAILED_TEXT = "The page could not be opened on this device. Try again.";
