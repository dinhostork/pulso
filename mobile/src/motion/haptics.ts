import * as Haptics from "expo-haptics";
import { Platform } from "react-native";

/** Feedback is a courtesy: a device that cannot vibrate, or fails to, says nothing. */
function play(vibrate: () => Promise<void>): void {
  if (Platform.OS === "web") return;
  try {
    vibrate().catch(() => undefined);
  } catch {
    // The native module is missing.
  }
}

/** The server confirmed a save or a mark. */
export function confirmHaptic(): void {
  play(() => Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light));
}

/** The reader's Opinion was published. */
export function publishedHaptic(): void {
  play(() => Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success));
}
