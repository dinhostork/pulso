import { useRouter } from "expo-router";
import type { ReactNode } from "react";

import type { RecommendationPreferences } from "@/api/types";
import { AppText } from "@/components/AppText";
import { Screen } from "@/components/Screen";
import { ErrorState, LoadingState } from "@/components/StatusState";
import { FEED_HREF } from "@/navigation/routes";
import { useAccountId } from "@/session/SessionProvider";

import { WRITE_FAILED_TEXT } from "./copy";
import { usePreferences } from "./usePreferences";

export const EDGES = ["bottom", "left", "right"] as const;

function LoadedPreferences({
  accountId,
  children,
}: {
  accountId: string;
  children: (accountId: string, preferences: RecommendationPreferences) => ReactNode;
}) {
  const router = useRouter();
  const query = usePreferences(accountId);
  if (query.data) return children(accountId, query.data);
  return (
    <Screen edges={[...EDGES]}>
      {query.isError && !query.isFetching ? (
        <ErrorState
          message="Your personalization settings could not be loaded."
          primary={{ label: "Try again", onPress: () => void query.refetch() }}
          secondary={{ label: "Go to Feed", onPress: () => router.dismissTo(FEED_HREF) }}
        />
      ) : (
        <LoadingState label="Loading your personalization settings" />
      )}
    </Screen>
  );
}

/** Renders `children` with confirmed preferences, and one loading or error state before them. */
export function PreferencesGate({
  children,
}: {
  children: (accountId: string, preferences: RecommendationPreferences) => ReactNode;
}) {
  const accountId = useAccountId();
  if (accountId === null) return null;
  return (
    <LoadedPreferences key={accountId} accountId={accountId}>
      {children}
    </LoadedPreferences>
  );
}

export function WriteFailure({ failed }: { failed: boolean }) {
  if (!failed) return null;
  return (
    <AppText tone="danger" accessibilityRole="alert" accessibilityLiveRegion="assertive">
      {WRITE_FAILED_TEXT}
    </AppText>
  );
}
