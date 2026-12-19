import { useLocalSearchParams } from "expo-router";

import { PulseScreen } from "@/features/perspectives/PulseScreen";

export default function StoryPulseRoute() {
  const { storyId } = useLocalSearchParams();
  return <PulseScreen storyIdParam={storyId} />;
}
