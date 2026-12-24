import { act, screen } from "expo-router/testing-library";

import { FOR_YOU_ENABLED } from "@/config/features";
import { readingProduct, renderReadingApp, storedSession } from "@/test-utils/readingApp";

// The real flag: #142 deletes it, and this file with it.
it.each(["/stories/45", "/stories/45/sources"])(
  "collects nothing and reads no preferences at %s while the flag is off",
  async (url) => {
    expect(FOR_YOU_ENABLED).toBe(false);
    const runtime = await storedSession("reader", readingProduct);
    await renderReadingApp(runtime, url);
    await screen.findByText("Story 45 headline");
    await act(() => jest.advanceTimersByTimeAsync(60_000));
    runtime.reading.tracker.setAppState("background");
    await act(() => jest.advanceTimersByTimeAsync(60_000));
    expect(runtime.reading.queue.diagnostics().queued).toBe(0);
    expect(
      runtime.productCalls.filter(({ path }) => /recommendation|reading-events/.test(path)),
    ).toEqual([]);
  },
);
