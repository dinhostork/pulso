import type { Href } from "expo-router";

import { isProductId } from "@/api/ids";

export const FEED_HREF = "/" as Href;
export const DISPLAY_NAME_HREF = "/account/display-name" as Href;
export const SAVED_HREF = "/saved" as Href;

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

export function storyOpinionsHref(storyId: string): Href {
  if (!isProductId(storyId)) throw new TypeError("invalid Story ID");
  return `/stories/${storyId}/opinions` as Href;
}

export function storyOpinionComposeHref(storyId: string, action?: "delete"): Href {
  if (!isProductId(storyId)) throw new TypeError("invalid Story ID");
  return `/stories/${storyId}/opinions/compose${action === "delete" ? "?action=delete" : ""}` as Href;
}

export function opinionHref(opinionId: string): Href {
  if (!isProductId(opinionId)) throw new TypeError("invalid Opinion ID");
  return `/opinions/${opinionId}` as Href;
}
