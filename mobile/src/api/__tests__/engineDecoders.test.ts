import { createMobileApi } from "../client";
import { decodePerspective, decodePerspectiveMemberPage, decodePulse } from "../decoders";
import { ApiError, DecodeError } from "../errors";
import { createTransport, type Transport, type TransportRequest } from "../transport";

import { classifyEngineReadFailure } from "@/features/perspectives/engineCache";
import { opinionEngineFixtures as f } from "@/test-utils/opinionEngineFixtures";

type Json = Record<string, any>;

/** A deep copy of `fixture` with `edit` applied, so a mutation never leaks into another test. */
function mutated(fixture: unknown, edit: (copy: Json) => void): Json {
  const copy = JSON.parse(JSON.stringify(fixture));
  edit(copy);
  return copy;
}

it("decodes every Opinion Engine success fixture without changing its fields", () => {
  for (const fixture of [f.pulse, f.pulseOther, f.pulseSmall, f.pulseEmpty, f.pulseUpdating]) {
    expect(decodePulse(fixture)).toEqual(fixture);
  }
  expect(decodePerspective(f.perspective)).toEqual(f.perspective);
  expect(decodePerspective(f.perspectiveOther)).toEqual(f.perspectiveOther);
  expect(decodePerspectiveMemberPage(f.perspectiveMembers)).toEqual(f.perspectiveMembers);
});

it.each([
  // Unknown enum values
  [
    "pulse.perspectives.state",
    () => decodePulse(mutated(f.pulse, (d) => (d.perspectives.state = "STALE"))),
  ],
  [
    "pulse.distribution[0].position",
    () => decodePulse(mutated(f.pulse, (d) => (d.distribution[0].position = "LIKE"))),
  ],
  [
    "pulse.viewer.position",
    () => decodePulse(mutated(f.pulse, (d) => (d.viewer.position = "NEUTRAL"))),
  ],
  [
    "pulse.perspectives.by_position[0].items[0].label_kind",
    () =>
      decodePulse(
        mutated(f.pulse, (d) => (d.perspectives.by_position[0].items[0].label_kind = "HUMAN")),
      ),
  ],
  [
    "perspective.state",
    () => decodePerspective(mutated(f.perspective, (d) => (d.state = "FAILED"))),
  ],
  [
    "perspective_members.ordering",
    () =>
      decodePerspectiveMemberPage(
        mutated(f.perspectiveMembers, (d) => (d.ordering = "most_marked")),
      ),
  ],
  // Missing members
  [
    "pulse.viewer.perspective_id",
    () => decodePulse(mutated(f.pulse, (d) => delete d.viewer.perspective_id)),
  ],
  ["pulse.perspectives", () => decodePulse(mutated(f.pulse, (d) => delete d.perspectives))],
  [
    "pulse.perspectives.generated_at",
    () => decodePulse(mutated(f.pulse, (d) => delete d.perspectives.generated_at)),
  ],
  ["pulse.distribution", () => decodePulse(mutated(f.pulse, (d) => d.distribution.pop()))],
  [
    "pulse.perspectives.by_position[0].unassigned_count",
    () =>
      decodePulse(mutated(f.pulse, (d) => delete d.perspectives.by_position[0].unassigned_count)),
  ],
  ["perspective.viewer", () => decodePerspective(mutated(f.perspective, (d) => delete d.viewer))],
  [
    "perspective.counterpoint_of",
    () => decodePerspective(mutated(f.perspective, (d) => delete d.counterpoint_of)),
  ],
  // Wrong ID and timestamp formats
  ["pulse.story_id", () => decodePulse(mutated(f.pulse, (d) => (d.story_id = 45)))],
  [
    "pulse.viewer.perspective_id",
    () => decodePulse(mutated(f.pulse, (d) => (d.viewer.perspective_id = 301))),
  ],
  [
    "pulse.perspectives.by_position[0].items[0].id",
    () =>
      decodePulse(mutated(f.pulse, (d) => (d.perspectives.by_position[0].items[0].id = "0301"))),
  ],
  ["perspective.id", () => decodePerspective(mutated(f.perspective, (d) => (d.id = 301)))],
  [
    "perspective.counterpoint.id",
    () => decodePerspective(mutated(f.perspective, (d) => (d.counterpoint.id = 303))),
  ],
  [
    "pulse.perspectives.generated_at",
    () => decodePulse(mutated(f.pulse, (d) => (d.perspectives.generated_at = "12/12/2026 10:05"))),
  ],
  [
    "perspective.generated_at",
    () => decodePerspective(mutated(f.perspective, (d) => (d.generated_at = 1765533900))),
  ],
  // Pulse arithmetic and visibility rules
  [
    "pulse.distribution",
    () => decodePulse(mutated(f.pulse, (d) => (d.distribution[0].percent = 45))),
  ],
  ["pulse.distribution", () => decodePulse(mutated(f.pulse, (d) => (d.participant_count = 24)))],
  [
    "pulse.distribution",
    () => decodePulse(mutated(f.pulseSmall, (d) => (d.distribution[0].percent = 57))),
  ],
  ["pulse.distribution", () => decodePulse(mutated(f.pulse, (d) => (d.percentages_shown = false)))],
  ["pulse.distribution", () => decodePulse(mutated(f.pulse, (d) => d.distribution.reverse()))],
  [
    "pulse.perspectives.by_position[0].items[0].position",
    () =>
      decodePulse(
        mutated(f.pulse, (d) => (d.perspectives.by_position[0].items[0].position = "OPPOSE")),
      ),
  ],
  [
    "pulse.perspectives.by_position[0].items[0].label_terms",
    () =>
      decodePulse(
        mutated(
          f.pulse,
          (d) => (d.perspectives.by_position[0].items[0].label_terms = ["a", "b", "c", "d", "e"]),
        ),
      ),
  ],
  // Only eligible published Opinions are visible; counterpoints carry no representative
  [
    "perspective.representatives[0].state",
    () =>
      decodePerspective(
        mutated(f.perspective, (d) => {
          d.representatives[0] = {
            ...d.representatives[0],
            state: "REMOVED",
            author: null,
            position: null,
            body: null,
            revision: null,
            represents_count: null,
          };
        }),
      ),
  ],
  [
    "perspective.counterpoint.representative",
    () =>
      decodePerspective(
        mutated(
          f.perspective,
          (d) => (d.counterpoint.representative = f.perspective.representatives[0]),
        ),
      ),
  ],
])("rejects a mutated fixture at %s", (path, run) => {
  expect(run).toThrow(DecodeError);
  expect(run).toThrow(expect.objectContaining({ path }));
});

it.each([
  [404, "perspective_not_found", "perspective_not_found"],
  [404, "perspective_changed", "perspective_changed"],
  [409, "generation_changed", "generation_changed"],
  [410, "story_unavailable", "story_unavailable"],
  [404, "story_not_found", "story_not_found"],
  [400, "invalid_cursor", "invalid_cursor"],
  [500, "server_error", "unavailable"],
  [409, "perspective_changed", "unavailable"],
] as const)("maps HTTP %i %s through the production transport", async (status, code, expected) => {
  const fixture = f.errors.find((error) => error.code === code) ?? { code, detail: "Test." };
  const fetch = jest.fn(async () => new Response(JSON.stringify(fixture), { status }));
  const transport = createTransport({ baseUrl: "https://api.example.test", fetch });
  const failure = await transport
    .request({ operation: "perspective.read", path: "/api/perspectives/301", authenticated: false })
    .catch((error: unknown) => error);

  expect(failure).toMatchObject({ kind: "http", status, code });
  expect(classifyEngineReadFailure(failure)).toBe(expected);
});

it("treats network, malformed and stale-session failures as non-specific outcomes", () => {
  expect(classifyEngineReadFailure(new ApiError("network", "pulse.read"))).toBe("unavailable");
  expect(classifyEngineReadFailure(new ApiError("malformed_dto", "pulse.read"))).toBe(
    "unavailable",
  );
  expect(classifyEngineReadFailure(new ApiError("stale_session", "pulse.read"))).toBe(
    "session_changed",
  );
  expect(classifyEngineReadFailure(new Error("boom"))).toBe("unavailable");
});

it("builds Pulse and Perspective routes from validated IDs and opaque cursors", async () => {
  const requests: TransportRequest<unknown>[] = [];
  const transport: Transport = {
    request: jest.fn(async <T>(request: TransportRequest<T>) => {
      requests.push(request as TransportRequest<unknown>);
      return undefined as T;
    }),
  };
  const api = createMobileApi(transport);
  const controller = new AbortController();

  await api.pulse("45", controller.signal);
  await api.perspective("301", controller.signal);
  await api.perspectiveMembers("301", {
    cursor: "signed:value",
    limit: 20,
    signal: controller.signal,
  });

  expect(requests.map((request) => [request.operation, request.path, request.method])).toEqual([
    ["pulse.read", "/api/stories/45/pulse", undefined],
    ["perspective.read", "/api/perspectives/301", undefined],
    [
      "perspective.members.read",
      "/api/perspectives/301/opinions?cursor=signed%3Avalue&limit=20",
      undefined,
    ],
  ]);
  expect(requests.every((request) => request.signal === controller.signal)).toBe(true);
  expect(() => api.pulse("045")).toThrow(TypeError);
  expect(() => api.perspective("301/opinions")).toThrow(TypeError);
  expect(() => api.perspectiveMembers("-1")).toThrow(TypeError);
});
