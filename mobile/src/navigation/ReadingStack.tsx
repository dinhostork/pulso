import { Stack } from "expo-router";

import { useReducedMotion, useTheme } from "@/theme";

/**
 * The authenticated stack: the Feed/Saved tabs with Story and source screens
 * pushed above them. Story screens show a native header whose back action
 * (and Android's system back) pops to the tabs; iOS keeps its edge swipe.
 */
export function ReadingStack() {
  const { colors, typography } = useTheme();
  const { fontFamily, fontWeight } = typography.label;
  const reduceMotion = useReducedMotion();
  return (
    <Stack
      screenOptions={{
        headerShown: false,
        animation: reduceMotion ? "none" : "default",
        contentStyle: { backgroundColor: colors.bgCanvas },
        headerStyle: { backgroundColor: colors.bgSurface },
        headerTintColor: colors.brandPrimary,
        headerTitleStyle: { color: colors.textPrimary, fontFamily, fontWeight },
        headerBackButtonDisplayMode: "minimal",
      }}
    >
      <Stack.Screen name="(tabs)" />
      <Stack.Screen
        name="stories/[storyId]/index"
        options={{ headerShown: true, title: "Story" }}
      />
      <Stack.Screen
        name="stories/[storyId]/sources"
        options={{ headerShown: true, title: "Sources" }}
      />
      <Stack.Screen
        name="stories/[storyId]/pulse"
        options={{ headerShown: true, title: "Pulse" }}
      />
      <Stack.Screen
        name="perspectives/[perspectiveId]"
        options={{ headerShown: true, title: "Perspective" }}
      />
      <Stack.Screen
        name="stories/[storyId]/opinions/index"
        options={{ headerShown: true, title: "Opinions" }}
      />
      <Stack.Screen
        name="stories/[storyId]/opinions/compose"
        options={{ headerShown: true, title: "Opinion" }}
      />
      <Stack.Screen
        name="account/display-name"
        options={{ headerShown: true, title: "Display name" }}
      />
      <Stack.Screen name="licences" options={{ headerShown: true, title: "Licences" }} />
      <Stack.Screen name="opinions/[opinionId]" options={{ headerShown: true, title: "Replies" }} />
      <Stack.Screen
        name="personalization/index"
        options={{ headerShown: true, title: "Personalization" }}
      />
      <Stack.Screen
        name="personalization/notice"
        options={{ headerShown: true, title: "For you" }}
      />
      <Stack.Screen name="personalization/areas" options={{ headerShown: true, title: "Areas" }} />
    </Stack>
  );
}
