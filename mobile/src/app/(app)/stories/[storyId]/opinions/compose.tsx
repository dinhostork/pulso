import { useLocalSearchParams } from "expo-router";

import { OpinionComposerScreen } from "@/features/opinions/OpinionComposerScreen";

export default function OpinionComposerRoute() {
  const { storyId } = useLocalSearchParams();
  return <OpinionComposerScreen storyIdParam={storyId} />;
}
