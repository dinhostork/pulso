import { fireEvent, screen, within } from "expo-router/testing-library";

import { opinionCoreFixtures as f } from "@/test-utils/opinionFixtures";
import { HEADER, REPLIES, response, visitThread } from "@/test-utils/opinionThread";
import { json } from "@/test-utils/readingApp";

const hint =
  "Marks that this argument represents your view. It is not a vote and does not change your position.";

it("announces the exact label, hint and selected state; avoids voting language in visible UI", async () => {
  await visitThread(({ path }) =>
    path === HEADER
      ? json({
          ...f.opinion,
          viewer: { ...f.opinion.viewer, is_author: false, represents_me: true },
        })
      : undefined,
  );
  const control = await screen.findByRole("button", { name: "Represents me" });
  expect(control).toHaveProp("accessibilityHint", hint);
  expect(control).toBeSelected();
  expect(screen.queryByText(/\b(like|vote|upvote)\b/i)).toBeNull();
});

it("explains a disabled own mark and routes Delete to the Opinion confirmation without writing", async () => {
  const { runtime } = await visitThread(({ path }) => {
    if (path === HEADER)
      return json({
        ...f.participationPublished.opinion,
        viewer: { ...f.participationPublished.opinion.viewer, is_author: true },
      });
    if (path.endsWith("/participation")) return json(f.participationPublished);
    if (path === REPLIES) return response();
  });
  const control = await screen.findByRole("button", { name: "Represents me" });
  expect(control).toBeDisabled();
  expect(screen.getByText("Your own Opinion")).toBeTruthy();
  await fireEvent.press(
    within(screen.getByTestId("opinion-29")).getByRole("button", { name: "Opinion options" }),
  );
  expect(screen.queryByRole("button", { name: "Report" })).toBeNull();
  await fireEvent.press(screen.getByRole("button", { name: "Delete Opinion" }));
  expect(await screen.findByText(/Your position on this Story will be withdrawn/)).toBeTruthy();
  expect(runtime.productCalls.filter((r) => r.method === "DELETE")).toHaveLength(0);
});
