import { createMobileApi } from "../client";
import { createTransport } from "../transport";

import { opinionServer } from "@/test-utils/opinionServer";

function fixtureRuntime() {
  const handler = opinionServer();
  const fetch = jest.fn(async (url: string | URL | Request, init?: RequestInit) => {
    const parsed = new URL(String(url));
    const token = new Headers(init?.headers).get("Authorization")?.replace("Bearer ", "");
    return handler({
      path: parsed.pathname,
      query: parsed.searchParams,
      method: init?.method ?? "GET",
      body: init?.body ? JSON.parse(String(init.body)) : undefined,
      user: token ?? null,
    });
  });
  return (user: string) =>
    createMobileApi(
      createTransport({
        baseUrl: "https://api.example.test",
        fetch,
        credentials: { accessToken: () => user, sessionEpoch: () => 1 },
      }),
    );
}

it("runs discussion writes through transport/decoders and isolates per-viewer reads", async () => {
  const api = fixtureRuntime();
  const reader = api("reader");
  const other = api("other");
  const published = await reader.publishOpinion("45", {
    client_request_id: "11111111-2222-4333-8444-555555555555",
    position: "SUPPORT",
    body: "Proposal",
  });
  expect((await reader.participation("45")).opinion?.id).toBe(published.id);
  expect((await other.participation("45")).opinion).toBeNull();
  const reply = await other.createReply(published.id, {
    client_request_id: "22222222-2222-4333-8444-555555555555",
    body: "Reply",
  });
  expect((await reader.replies(published.id)).results[0].viewer.is_author).toBe(false);
  expect(
    (await other.editReply(reply.id, { body: "Edited reply", expected_revision: 1 })).revision,
  ).toBe(2);
  expect((await other.setRepresentsMe(published.id)).represents_count).toBe(1);
  await reader.editOpinion(published.id, {
    position: "PARTIAL",
    body: "Edited proposal",
    expected_revision: 1,
  });
  expect((await other.opinion(published.id)).viewer.represents_me_outdated).toBe(true);
  expect((await reader.opinion(published.id)).viewer.represents_me).toBe(false);
  expect(await other.reportOpinion(published.id, "OTHER")).toMatchObject({ reported: true });
  expect(await reader.reportReply(reply.id, "SPAM")).toMatchObject({ target: { kind: "reply" } });
  expect((await other.clearRepresentsMe(published.id)).represents_count).toBe(0);
  expect((await reader.updateDisplayName("Ana")).display_name).toBe("Ana");
  await other.deleteReply(reply.id);
  await reader.deleteOpinion(published.id);
  expect((await reader.storyOpinions("45")).results.some((row) => row.id === published.id)).toBe(
    false,
  );
});
