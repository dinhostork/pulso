import { screen, waitFor } from "expo-router/testing-library";

import { FOR_YOU_ENABLED } from "@/config/features";
import { readingProduct, renderReadingApp, storedSession } from "@/test-utils/readingApp";

// The real flag: #142 deletes it, and this file with it.
it.each(["/", "/personalization", "/personalization/notice", "/personalization/areas"])(
  "keeps %s on the Feed, without an entry or a Recommendation request, while the flag is off",
  async (url) => {
    expect(FOR_YOU_ENABLED).toBe(false);
    const runtime = await storedSession("reader", readingProduct);
    const app = await renderReadingApp(runtime, url);
    expect(await screen.findByRole("header", { name: "Feed" })).toBeTruthy();
    await waitFor(() => expect(app.pathname()).toBe("/"));
    expect(screen.queryByRole("button", { name: "Personalization" })).toBeNull();
    expect(screen.queryByRole("tab", { name: "For you" })).toBeNull();
    const recommendation = /recommendation|for-you|reading-events/;
    expect(runtime.productCalls.filter(({ path }) => recommendation.test(path))).toEqual([]);
  },
);
