import { router } from "expo-router";
import { act, fireEvent, screen, waitFor, within } from "expo-router/testing-library";

import { opinionHref } from "@/navigation/routes";
import { queryKeys } from "@/server-state/query";
import { opinionCoreFixtures as f } from "@/test-utils/opinionFixtures";
import {
  error,
  HEADER,
  publicReply,
  REPLIES,
  response,
  THREAD,
  visitThread,
} from "@/test-utils/opinionThread";
import { json } from "@/test-utils/readingApp";
import { deferred } from "@/test-utils/stories";

const markPath = `${HEADER}/represents-me`;
const reportPath = `${HEADER}/report`;
const replyReport = "/api/replies/37/report";
const parent = { ...f.opinion, viewer: { ...f.opinion.viewer, is_author: false, reported: false } };
const confirmed = (kind: "opinion" | "reply", id: string, reason: string) =>
  json({ target: { kind, id }, reported: true, reason });

async function openReport(kind: "Opinion" | "Reply" = "Opinion", label = "Report") {
  const card = await screen.findByTestId(kind === "Opinion" ? "opinion-29" : "reply-37");
  await fireEvent.press(within(card).getByRole("button", { name: `${kind} options` }));
  await fireEvent.press(await within(card).findByRole("button", { name: label }));
}

it("sends a private report, then exposes an already-reported reason update", async () => {
  const { runtime } = await visitThread(({ path, body }) => {
    if (path === HEADER) return json(parent);
    if (path === replyReport) return confirmed("reply", "37", (body as { reason: string }).reason);
    if (path === REPLIES) return response([publicReply]);
  });
  await openReport("Reply");
  await fireEvent.press(screen.getByRole("radio", { name: "Harassment" }));
  await fireEvent.press(screen.getByRole("button", { name: "Send report" }));
  expect(await screen.findByText("Thanks. Pulso's team will review it.")).toBeTruthy();
  await fireEvent.press(screen.getByRole("button", { name: "Done" }));
  await openReport("Reply", "Change report reason");
  expect(screen.getByText("You reported this")).toBeTruthy();
  await fireEvent.press(screen.getByRole("radio", { name: "Private information" }));
  await fireEvent.press(screen.getByRole("button", { name: "Update report" }));
  expect(await screen.findByText("Thanks. Pulso's team will review it.")).toBeTruthy();
  expect(runtime.productCalls.filter((r) => r.path === replyReport).map((r) => r.body)).toEqual([
    { reason: "HARASSMENT" },
    { reason: "PRIVATE_INFORMATION" },
  ]);
  expect(runtime.queryClient.getQueryData(queryKeys.replies("1", "29"))).toMatchObject({
    pages: [{ results: [{ viewer: { reported: true } }] }],
  });
});

it.each([
  [409, "content_not_open", "This content can no longer be reported."],
  [410, "story_unavailable", "This Story is no longer available."],
  [429, "rate_limited", "Too many reports. Wait before trying again."],
] as const)(
  "shows a visible result for %s and refreshes closed targets on dismissal",
  async (status, code, message) => {
    let attempted = false;
    const { runtime } = await visitThread(({ path }) => {
      if (path === reportPath) {
        attempted = true;
        return error(status, code);
      }
      if (path === HEADER) return attempted && status === 410 ? error(410, code) : json(parent);
    });
    await openReport();
    await fireEvent.press(screen.getByRole("radio", { name: "Spam" }));
    await fireEvent.press(screen.getByRole("button", { name: "Send report" }));
    expect(await screen.findByText(message)).toBeTruthy();
    expect(runtime.productCalls.filter((r) => r.path === reportPath)).toHaveLength(1);
    if (status !== 429) {
      await fireEvent.press(screen.getByRole("button", { name: "Done" }));
      await waitFor(() =>
        expect(runtime.productCalls.filter((r) => r.path === HEADER)).toHaveLength(2),
      );
    } else expect(screen.getByRole("button", { name: "Try again" })).toBeEnabled();
  },
);

it("does not let late marks or reports recreate the departing account's caches", async () => {
  const mark = deferred<Response>(),
    report = deferred<Response>();
  const { runtime, app } = await visitThread(({ path }) =>
    path === HEADER
      ? json(parent)
      : path === markPath
        ? mark.promise
        : path === reportPath
          ? report.promise
          : undefined,
  );
  await fireEvent.press(await screen.findByRole("button", { name: "Represents me" }));
  await openReport();
  await fireEvent.press(screen.getByRole("radio", { name: "Spam" }));
  await fireEvent.press(screen.getByRole("button", { name: "Send report" }));
  await waitFor(() =>
    expect(runtime.queryClient.isMutating({ mutationKey: queryKeys.account("1") })).toBe(2),
  );
  await act(async () => {
    await runtime.controller.signIn("other", "secret-b");
  });
  if (app.pathname() !== THREAD) await act(() => router.push(opinionHref("29")));
  expect(await screen.findByRole("button", { name: "Represents me" })).not.toBeSelected();
  await act(() => {
    mark.resolve(json({ opinion_id: "29", represents_me: true, represents_count: 9 }));
    report.resolve(confirmed("opinion", "29", "SPAM"));
  });
  expect(runtime.queryClient.isMutating({ mutationKey: queryKeys.account("1") })).toBe(0);
  expect(runtime.queryClient.getQueriesData({ queryKey: queryKeys.account("1") })).toEqual([]);
  expect(screen.queryByText(/Thanks. Pulso/)).toBeNull();
});
