import type { ReactNode } from "react";

import { AppText } from "./AppText";

/** Names a part of a screen, for the eye and for screen readers. */
export function SectionHeading({ children }: { children: ReactNode }) {
  return (
    <AppText accessibilityRole="header" tone="secondary" variant="overline">
      {children}
    </AppText>
  );
}
