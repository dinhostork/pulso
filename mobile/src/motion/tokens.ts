import { Easing } from "react-native-reanimated";

/** The approved durations of docs/ux/phase-7/README.md, in milliseconds. */
export const DURATION = {
  /** Something leaves: exits are shorter than entries. */
  fast: 120,
  /** Something enters, or changes its selection. */
  base: 200,
  /** A bar or a screen follows an action. */
  slow: 320,
  /** The bars of the Pulse, once per visit. */
  reveal: 600,
  // Named exceptions: one moment each.
  opening: 480,
  endOfSelection: 700,
  save: 240,
  loadingToContent: 160,
} as const;

/** Between two rows of the Pulse. */
export const REVEAL_STAGGER = 60;

export const ENTER_EASING = Easing.bezier(0.2, 0, 0, 1);
