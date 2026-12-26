import { ErrorState } from "@/components/StatusState";
import { FOR_YOU_FAILED_TEXT } from "@/features/recommendation/copy";

/** A failed For you is always said out loud: the app never shows Latest in its place. */
export function ForYouError({
  onRetry,
  onShowLatest,
}: {
  onRetry: () => void;
  onShowLatest: () => void;
}) {
  return (
    <ErrorState
      message={FOR_YOU_FAILED_TEXT}
      primary={{ label: "Try again", onPress: onRetry }}
      secondary={{ label: "Show Latest", onPress: onShowLatest }}
    />
  );
}
