import {
  decodeOpinion,
  decodeOpinionPage,
  decodeParticipation,
  decodeReplyPage,
  decodeReportResult,
  decodeRepresentsMeResult,
  decodeSessionAccount,
} from "../decoders";
import { DecodeError } from "../errors";
import { createTransport } from "../transport";

import { opinionCoreFixtures as f } from "@/test-utils/opinionFixtures";

it("decodes each Opinion Core success fixture without changing its fields", () => {
  expect(decodeOpinion(f.opinion)).toEqual(f.opinion);
  expect(decodeOpinionPage(f.opinionPage)).toEqual(f.opinionPage);
  expect(decodeOpinionPage(f.opinionPageOther)).toEqual(f.opinionPageOther);
  expect(decodeReplyPage(f.replyPage)).toEqual(f.replyPage);
  for (const fixture of [
    f.participationNone,
    f.participationPublished,
    f.participationRemoved,
    f.participationUnavailable,
  ]) {
    expect(decodeParticipation(fixture)).toEqual(fixture);
  }
  expect(decodeReportResult(f.report)).toEqual(f.report);
  expect(decodeRepresentsMeResult(f.representsMe)).toEqual(f.representsMe);
  expect(decodeSessionAccount(f.me)).toEqual(f.me);
  expect(decodeSessionAccount({ id: 3, username: "reader" })).toEqual({
    id: "3",
    username: "reader",
    display_name: null,
  });
});

it.each([
  ["opinion.position", () => decodeOpinion({ ...f.opinion, position: "LIKE" })],
  ["opinion.id", () => decodeOpinion({ ...f.opinion, id: 29 })],
  ["opinion.body", () => decodeOpinion({ ...f.opinionPage.results[1], body: "must stay hidden" })],
  ["opinion.viewer", () => decodeOpinion({ ...f.opinion, viewer: undefined })],
  ["opinion.revision", () => decodeOpinion({ ...f.opinion, revision: 0 })],
  ["opinions.ordering", () => decodeOpinionPage({ ...f.opinionPage, ordering: "popular" })],
  [
    "replies.results[0].state",
    () =>
      decodeReplyPage({
        ...f.replyPage,
        results: [{ ...f.replyPage.results[0], state: "REMOVED" }],
      }),
  ],
  [
    "participation.opinion.moderation",
    () =>
      decodeParticipation({
        ...f.participationRemoved,
        opinion: { ...f.participationRemoved.opinion, moderation: undefined },
      }),
  ],
  [
    "report.target.id",
    () => decodeReportResult({ ...f.report, target: { kind: "opinion", id: "029" } }),
  ],
  ["me.display_name", () => decodeSessionAccount({ ...f.me, display_name: 42 })],
])("rejects a mutated fixture at %s", (path, run) => {
  expect(run).toThrow(DecodeError);
  expect(run).toThrow(expect.objectContaining({ path }));
});

it("normalizes every error fixture through the production transport", async () => {
  const statuses = [400, 409, 409, 403, 409, 410, 429];
  for (const [i, value] of f.errors.entries()) {
    const fetch = jest.fn(
      async () =>
        new Response(JSON.stringify(value), {
          status: statuses[i],
          headers: statuses[i] === 429 ? { "Retry-After": "9" } : {},
        }),
    );
    const transport = createTransport({ baseUrl: "https://api.example.test", fetch });
    await expect(
      transport.request({
        operation: "opinion.publish",
        path: "/api/stories/45/opinions",
        method: "POST",
        authenticated: false,
      }),
    ).rejects.toMatchObject({
      kind: "http",
      status: statuses[i],
      code: value.code,
      detail: value.detail,
      ...(value.fields ? { fields: value.fields } : {}),
      ...(statuses[i] === 429 ? { retryAfterSeconds: 9 } : {}),
    });
  }
});

it("only accepts a well-formed reply request ID for the author", () => {
  const sample = f.replyPage.results[0];
  const requestId = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
  const fixture = (isAuthor: boolean, key: string) => ({
    ...sample,
    viewer: { ...sample.viewer, is_author: isAuthor, client_request_id: key },
  });
  expect(
    decodeReplyPage({ ...f.replyPage, results: [fixture(true, requestId)] }).results[0].viewer,
  ).toMatchObject({ is_author: true, client_request_id: requestId });
  expect(() => decodeReplyPage({ ...f.replyPage, results: [fixture(false, requestId)] })).toThrow(
    DecodeError,
  );
  expect(() => decodeReplyPage({ ...f.replyPage, results: [fixture(true, "invalid")] })).toThrow(
    DecodeError,
  );
});
