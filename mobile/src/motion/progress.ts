import { useEffect } from "react";
import {
  ReduceMotion,
  useSharedValue,
  withDelay,
  withSpring,
  withTiming,
  type SharedValue,
} from "react-native-reanimated";

import { useReducedMotion } from "@/theme";

import { ENTER_EASING } from "./tokens";

export interface Movement {
  duration: number;
  delay?: number;
  /** Overshoots a little and settles, in the same total time. */
  spring?: boolean;
}

/** Reanimated reads the platform setting only when the app starts; `useProgress` follows it. */
const reduceMotion = ReduceMotion.Never;

function move(target: number, { duration, delay = 0, spring = false }: Movement) {
  const movement = spring
    ? // A spring takes one and a half times its `duration` to settle.
      withSpring(target, { dampingRatio: 0.6, duration: duration / 1.5, reduceMotion })
    : withTiming(target, { duration, easing: ENTER_EASING, reduceMotion });
  return delay ? withDelay(delay, movement, reduceMotion) : movement;
}

/**
 * A number that starts at `from` and moves to `target`, and again whenever
 * `target` changes. A new target takes over from wherever the last one stopped.
 * With reduced motion it is always at `target`. Nothing waits for it to arrive.
 */
export function useProgress(from: number, target: number, movement: Movement): SharedValue<number> {
  const reduced = useReducedMotion();
  const progress = useSharedValue(reduced ? target : from);
  const { duration, delay, spring } = movement;
  useEffect(() => {
    progress.set(reduced ? target : move(target, { duration, delay, spring }));
  }, [progress, reduced, target, duration, delay, spring]);
  return progress;
}
