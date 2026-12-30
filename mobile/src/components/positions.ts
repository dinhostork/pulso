import type { PositionValue } from "@/api/types";
import type { Palette } from "@/theme";

/**
 * The only names of the positions (docs/ux/README.md, "Position names"). `name`
 * is the position itself: options, filters and the Pulse. `does` is what a person
 * does: the tag beside an author or on a Perspective.
 */
export const POSITIONS = {
  SUPPORT: {
    name: "Support",
    does: "Supports",
    accent: "positionSupport",
    soft: "positionSupportSoft",
  },
  OPPOSE: {
    name: "Oppose",
    does: "Opposes",
    accent: "positionOppose",
    soft: "positionOpposeSoft",
  },
  PARTIAL: {
    name: "Partly support",
    does: "Partly supports",
    accent: "positionPartial",
    soft: "positionPartialSoft",
  },
  UNDECIDED: {
    name: "Still forming a view",
    does: "Still forming a view",
    accent: "positionUndecided",
    soft: "positionUndecidedSoft",
  },
} as const satisfies Record<
  PositionValue,
  { name: string; does: string; accent: keyof Palette; soft: keyof Palette }
>;
