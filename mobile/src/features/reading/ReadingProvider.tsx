import { createContext, useContext, useEffect, type ReactNode } from "react";
import { AppState } from "react-native";

import type { ReadingCollection } from "./collection";

const CollectionContext = createContext<ReadingCollection | null>(null);

export function ReadingProvider({
  collection,
  children,
}: {
  collection: ReadingCollection;
  children: ReactNode;
}) {
  useEffect(() => {
    collection.tracker.setAppState(AppState.currentState);
    const subscription = AppState.addEventListener("change", (state) =>
      collection.tracker.setAppState(state),
    );
    return () => subscription.remove();
  }, [collection]);
  return <CollectionContext.Provider value={collection}>{children}</CollectionContext.Provider>;
}

export function useReadingCollection(): ReadingCollection {
  const collection = useContext(CollectionContext);
  if (collection === null)
    throw new Error("useReadingCollection must be used inside ReadingProvider");
  return collection;
}
