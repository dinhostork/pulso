import { QueryClientProvider } from "@tanstack/react-query";
import { Stack } from "expo-router";
import * as SplashScreen from "expo-splash-screen";
import { StatusBar } from "expo-status-bar";
import { SafeAreaProvider } from "react-native-safe-area-context";

import { MobileApiProvider } from "@/api/MobileApiProvider";
import { ImpressionQueueProvider } from "@/features/impressions/FeedImpressions";
import { ReadingProvider } from "@/features/reading/ReadingProvider";
import { sessionRuntime } from "@/session/runtime";
import { SessionProvider } from "@/session/SessionProvider";
import { ThemeFonts } from "@/theme";

// ThemeFonts hides it. The session starts to restore meanwhile, outside ThemeFonts.
void SplashScreen.preventAutoHideAsync().catch(() => undefined);

/** `EXPO_PUBLIC_GALLERY=1 npx expo start`. A production bundle drops the whole branch. */
const Gallery =
  __DEV__ && process.env.EXPO_PUBLIC_GALLERY === "1"
    ? // eslint-disable-next-line @typescript-eslint/no-require-imports -- an import would ship it
      (require("@/dev/ComponentGallery") as typeof import("@/dev/ComponentGallery"))
        .ComponentGallery
    : null;

export default function RootLayout() {
  return (
    <QueryClientProvider client={sessionRuntime.queryClient}>
      <MobileApiProvider api={sessionRuntime.api}>
        <ImpressionQueueProvider queue={sessionRuntime.impressions}>
          <SessionProvider controller={sessionRuntime.controller}>
            <ReadingProvider collection={sessionRuntime.reading}>
              <SafeAreaProvider>
                <StatusBar style="auto" />
                <ThemeFonts>
                  {Gallery ? <Gallery /> : <Stack screenOptions={{ headerShown: false }} />}
                </ThemeFonts>
              </SafeAreaProvider>
            </ReadingProvider>
          </SessionProvider>
        </ImpressionQueueProvider>
      </MobileApiProvider>
    </QueryClientProvider>
  );
}
