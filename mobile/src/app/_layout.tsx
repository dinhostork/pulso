import { QueryClientProvider } from "@tanstack/react-query";
import { Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { SafeAreaProvider } from "react-native-safe-area-context";

import { MobileApiProvider } from "@/api/MobileApiProvider";
import { ImpressionQueueProvider } from "@/features/impressions/FeedImpressions";
import { ReadingProvider } from "@/features/reading/ReadingProvider";
import { sessionRuntime } from "@/session/runtime";
import { SessionProvider } from "@/session/SessionProvider";

export default function RootLayout() {
  return (
    <QueryClientProvider client={sessionRuntime.queryClient}>
      <MobileApiProvider api={sessionRuntime.api}>
        <ImpressionQueueProvider queue={sessionRuntime.impressions}>
          <SessionProvider controller={sessionRuntime.controller}>
            <ReadingProvider collection={sessionRuntime.reading}>
              <SafeAreaProvider>
                <StatusBar style="auto" />
                <Stack screenOptions={{ headerShown: false }} />
              </SafeAreaProvider>
            </ReadingProvider>
          </SessionProvider>
        </ImpressionQueueProvider>
      </MobileApiProvider>
    </QueryClientProvider>
  );
}
