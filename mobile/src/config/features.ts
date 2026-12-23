/**
 * Whether the Story's Discussion entrance opens the Pulse instead of the
 * Phase 4 Opinion list. Off until #98: the Pulse decoder requires
 * `perspectives`, which the API does not serve yet, so the screen could only
 * show its error state. #98 deletes this flag.
 */
export const PULSE_ENTRANCE_ENABLED: boolean = false;
