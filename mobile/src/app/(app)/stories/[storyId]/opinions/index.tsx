import { useLocalSearchParams } from "expo-router";

import { StoryOpinionsScreen } from "@/features/opinions/StoryOpinionsScreen";

export default function StoryOpinionsRoute() {
  const { storyId, position } = useLocalSearchParams();
  return <StoryOpinionsScreen storyIdParam={storyId} positionParam={position} />;
}
