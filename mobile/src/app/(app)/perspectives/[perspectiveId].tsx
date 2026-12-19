import { useLocalSearchParams } from "expo-router";

import { PerspectiveScreen } from "@/features/perspectives/PerspectiveScreen";

export default function PerspectiveRoute() {
  const { perspectiveId } = useLocalSearchParams();
  return <PerspectiveScreen perspectiveIdParam={perspectiveId} />;
}
