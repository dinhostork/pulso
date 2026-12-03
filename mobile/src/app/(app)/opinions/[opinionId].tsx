import { useLocalSearchParams } from "expo-router";

import { OpinionThreadScreen } from "@/features/opinions/OpinionThreadScreen";

export default function OpinionThreadRoute() {
  const { opinionId } = useLocalSearchParams();
  return <OpinionThreadScreen opinionIdParam={opinionId} />;
}
