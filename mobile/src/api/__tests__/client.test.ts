import { createMobileApi } from "../client";
import type { Transport, TransportRequest } from "../transport";

describe("typed API helpers", () => {
  it("constructs only relative product routes and forwards cancellation", async () => {
    const requests: TransportRequest<unknown>[] = [];
    const transport: Transport = {
      request: jest.fn(async <T>(request: TransportRequest<T>) => {
        requests.push(request as TransportRequest<unknown>);
        return undefined as T;
      }),
    };
    const api = createMobileApi(transport);
    const controller = new AbortController();

    await api.feed({ cursor: "signed:value", limit: 20, signal: controller.signal });
    await api.story("9007199254740993", controller.signal);
    await api.sources("42", { synthesisId: "77", signal: controller.signal });
    await api.bookmarks({ limit: 10, signal: controller.signal });
    await api.saveBookmark("42", controller.signal);
    await api.removeBookmark("42", controller.signal);
    await api.reportFeedImpressions([], controller.signal);

    expect(requests.map((request) => request.path)).toEqual([
      "/api/feed?cursor=signed%3Avalue&limit=20",
      "/api/stories/9007199254740993",
      "/api/stories/42/sources?synthesis_id=77",
      "/api/bookmarks?limit=10",
      "/api/bookmarks/42",
      "/api/bookmarks/42",
      "/api/feed-impressions",
    ]);
    expect(requests.every((request) => request.signal === controller.signal)).toBe(true);
    expect(requests[4].body).toBeUndefined();
  });

  it("rejects Number-like or foreign identifiers before transport", () => {
    const transport: Transport = { request: jest.fn() };
    const api = createMobileApi(transport);
    expect(() => api.story("9007199254740992.0")).toThrow(TypeError);
    expect(() => api.story("https://foreign.example/1")).toThrow(TypeError);
    expect(transport.request).not.toHaveBeenCalled();
  });
});

describe("Opinion Core routes", () => {
  it("validates IDs, keeps payloads out of URLs and matches each wire method", async () => {
    const requests: TransportRequest<unknown>[] = [];
    const transport: Transport = {
      request: jest.fn(async <T>(request: TransportRequest<T>) => {
        requests.push(request as TransportRequest<unknown>);
        return undefined as T;
      }),
    };
    const api = createMobileApi(transport);
    const write = {
      body: "Private draft",
      client_request_id: "11111111-2222-4333-8444-555555555555",
    };
    const edit = { body: write.body, expected_revision: 2 };
    const signal = new AbortController().signal;
    await api.storyOpinions("45", {
      cursor: "signed:token",
      position: "PARTIAL",
      limit: 20,
      signal,
    });
    await api.publishOpinion("45", { ...write, position: "SUPPORT" }, signal);
    await api.participation("45", signal);
    await api.opinion("29", signal);
    await api.editOpinion("29", { ...edit, position: "OPPOSE" }, signal);
    await api.deleteOpinion("29", signal);
    await api.replies("29", { limit: 3, signal });
    await api.createReply("29", write, signal);
    await api.editReply("37", edit, signal);
    await api.deleteReply("37", signal);
    await api.setRepresentsMe("29", signal);
    await api.clearRepresentsMe("29", signal);
    await api.reportOpinion("29", "SPAM", signal);
    await api.reportReply("37", "OTHER", signal);
    await api.updateDisplayName("Ana Luz", signal);
    expect(
      requests.map((request) => [request.method ?? "GET", request.path, request.body]),
    ).toEqual([
      [
        "GET",
        "/api/stories/45/opinions?cursor=signed%3Atoken&limit=20&position=PARTIAL",
        undefined,
      ],
      ["POST", "/api/stories/45/opinions", { ...write, position: "SUPPORT" }],
      ["GET", "/api/stories/45/participation", undefined],
      ["GET", "/api/opinions/29", undefined],
      ["PATCH", "/api/opinions/29", { ...edit, position: "OPPOSE" }],
      ["DELETE", "/api/opinions/29", undefined],
      ["GET", "/api/opinions/29/replies?limit=3", undefined],
      ["POST", "/api/opinions/29/replies", write],
      ["PATCH", "/api/replies/37", edit],
      ["DELETE", "/api/replies/37", undefined],
      ["PUT", "/api/opinions/29/represents-me", {}],
      ["DELETE", "/api/opinions/29/represents-me", undefined],
      ["PUT", "/api/opinions/29/report", { reason: "SPAM" }],
      ["PUT", "/api/replies/37/report", { reason: "OTHER" }],
      ["PATCH", "/api/auth/me", { display_name: "Ana Luz" }],
    ]);
    expect(requests.every((request) => request.signal === signal)).toBe(true);
    expect(() => api.storyOpinions("45/../20")).toThrow(TypeError);
    expect(() => api.opinion("029")).toThrow(TypeError);
    expect(() => api.opinion("29\n")).toThrow(TypeError);
    expect(() => api.opinion(29 as unknown as string)).toThrow(TypeError);
    expect(() => api.opinion("9223372036854775808")).toThrow(TypeError);
    expect(() => api.clearRepresentsMe("0")).toThrow(TypeError);
    expect(() => api.editReply("43.0", edit)).toThrow(TypeError);
    expect(transport.request).toHaveBeenCalledTimes(15);
  });
});
