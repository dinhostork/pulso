import type { Href } from "expo-router";

import { isProductId } from "@/api/ids";
import { POSITION_VALUES, type PositionValue } from "@/api/types";

export const FEED_HREF = "/" as Href;
export const DISPLAY_NAME_HREF = "/account/display-name" as Href;
export const SAVED_HREF = "/saved" as Href;
export const LICENCES_HREF = "/licences" as Href;
export const PERSONALIZATION_HREF = "/personalization" as Href;
export const PERSONALIZATION_NOTICE_HREF = "/personalization/notice" as Href;

/** `first-use` continues the notice: the screen then leads to the Feed, not back. */
export function personalizationAreasHref(from?: "first-use"): Href {
  return `/personalization/areas${from ? `?from=${from}` : ""}` as Href;
}

/** Route params arrive as strings (or arrays for repeated keys); anything else is invalid. */
export function parseStoryId(value: unknown): string | null {
  return isProductId(value) ? value : null;
}

/** Routes carry Story IDs only, never tokens or publisher URLs. */
export function storyHref(storyId: string): Href {
  return `/stories/${storyId}` as Href;
}

export function storySourcesHref(storyId: string): Href {
  return `/stories/${storyId}/sources` as Href;
}

/** The Phase 4 Opinion list, optionally opened on one position filter. */
export function storyOpinionsHref(storyId: string, position?: PositionValue): Href {
  if (!isProductId(storyId)) throw new TypeError("invalid Story ID");
  if (position !== undefined && !POSITION_VALUES.includes(position))
    throw new TypeError("invalid position filter");
  return `/stories/${storyId}/opinions${position ? `?position=${position}` : ""}` as Href;
}

/** A route's position filter: one known value, else no filter. */
export function parsePositionFilter(value: unknown): PositionValue | null {
  return typeof value === "string" && (POSITION_VALUES as readonly string[]).includes(value)
    ? (value as PositionValue)
    : null;
}

export function storyPulseHref(storyId: string): Href {
  if (!isProductId(storyId)) throw new TypeError("invalid Story ID");
  return `/stories/${storyId}/pulse` as Href;
}

export function storyOpinionComposeHref(storyId: string, action?: "delete"): Href {
  if (!isProductId(storyId)) throw new TypeError("invalid Story ID");
  return `/stories/${storyId}/opinions/compose${action === "delete" ? "?action=delete" : ""}` as Href;
}

/** Route params arrive as strings; a Perspective link carries only its lineage ID. */
export function parsePerspectiveId(value: unknown): string | null {
  return isProductId(value) ? value : null;
}

/** A Perspective's details (#99): the lineage ID only, never the Story or a generation. */
export function perspectiveHref(perspectiveId: string): Href {
  if (!isProductId(perspectiveId)) throw new TypeError("invalid Perspective ID");
  return `/perspectives/${perspectiveId}` as Href;
}

export function opinionHref(opinionId: string): Href {
  if (!isProductId(opinionId)) throw new TypeError("invalid Opinion ID");
  return `/opinions/${opinionId}` as Href;
}
