import { ApiError } from "@/api/errors";
import {
  invalidateStoryPulse,
  resetMembersOnGenerationChange,
} from "@/features/perspectives/engineCache";

import { clearAccountServerState, createQueryClient, queryKeys } from "./query";

function engineKeys(account: string) {
  return [
    queryKeys.pulse(account, "45"),
    queryKeys.perspective(account, "301"),
    queryKeys.perspectiveMembers(account, "301"),
  ];
}

it("keeps Pulse and Perspective reads under the account prefix", () => {
  expect(engineKeys("1")).toEqual([
    ["account", "1", "pulse", "45"],
    ["account", "1", "perspective", "301"],
    ["account", "1", "perspective-members", "301"],
  ]);
  expect(() => queryKeys.pulse("1", "045")).toThrow(TypeError);
  expect(() => queryKeys.perspective(1 as unknown as string, "301")).toThrow(TypeError);
  expect(() => queryKeys.perspectiveMembers("1", "301\n")).toThrow(TypeError);
});

it("drops the departing account's Engine reads on sign-out or account switch only", async () => {
  const client = createQueryClient();
  for (const account of ["1", "2"]) {
    for (const key of engineKeys(account)) client.setQueryData(key, { account });
  }

  await clearAccountServerState(client, "1");

  for (const key of engineKeys("1")) expect(client.getQueryData(key)).toBeUndefined();
  for (const key of engineKeys("2")) expect(client.getQueryData(key)).toEqual({ account: "2" });
  client.clear();
});

it("invalidates only the written Story's Pulse", async () => {
  const client = createQueryClient();
  for (const story of ["45", "46"]) client.setQueryData(queryKeys.pulse("1", story), { story });

  await invalidateStoryPulse(client, "1", "45");

  expect(client.getQueryState(queryKeys.pulse("1", "45"))?.isInvalidated).toBe(true);
  expect(client.getQueryState(queryKeys.pulse("1", "46"))?.isInvalidated).toBe(false);
  client.clear();
});

it("restarts member pages from the first page when the generation changed", async () => {
  const client = createQueryClient();
  const key = queryKeys.perspectiveMembers("1", "301");
  const load = async () =>
    client.fetchInfiniteQuery({
      queryKey: key,
      queryFn: async ({ pageParam }) => ({ page: pageParam }),
      initialPageParam: 1,
      getNextPageParam: (last: { page: number }) => last.page + 1,
      pages: 2,
    });
  await load();
  expect(client.getQueryData<{ pages: unknown[] }>(key)?.pages).toHaveLength(2);

  const other = new ApiError("http", "perspective.members.read", {
    status: 400,
    code: "invalid_cursor",
  });
  expect(resetMembersOnGenerationChange(client, "1", "301", other)).toBeNull();
  expect(client.getQueryData<{ pages: unknown[] }>(key)?.pages).toHaveLength(2);

  const changed = new ApiError("http", "perspective.members.read", {
    status: 409,
    code: "generation_changed",
  });
  await resetMembersOnGenerationChange(client, "1", "301", changed);
  expect(client.getQueryData(key)).toBeUndefined();
  client.clear();
});
