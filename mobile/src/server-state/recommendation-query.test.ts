import { clearAccountServerState, createQueryClient, queryKeys } from "./query";

function reads(account: string) {
  return [queryKeys.forYou(account), queryKeys.recommendationPreferences(account)];
}

function writes(account: string) {
  return [queryKeys.recommendationWrite(account), queryKeys.dismissalWrite(account, "45")];
}

it("keeps Recommendation state under the account prefix and apart from Latest", () => {
  expect([...reads("1"), ...writes("1")]).toEqual([
    ["account", "1", "for-you"],
    ["account", "1", "recommendation-preferences"],
    ["account", "1", "recommendation-write"],
    ["account", "1", "dismissal-write", "45"],
  ]);
  expect(queryKeys.forYou("1")).not.toEqual(queryKeys.feed("1"));
  expect(() => queryKeys.forYou("access.token.value")).toThrow(TypeError);
  expect(() => queryKeys.dismissalWrite("1", "045")).toThrow(TypeError);
});

it("drops the departing account's Recommendation cache and pending writes only", async () => {
  const client = createQueryClient();
  for (const account of ["1", "2"]) {
    for (const key of reads(account)) client.setQueryData(key, { account });
    for (const mutationKey of writes(account))
      client.getMutationCache().build(client, { mutationKey });
  }

  await clearAccountServerState(client, "1");

  for (const key of reads("1")) expect(client.getQueryData(key)).toBeUndefined();
  for (const key of reads("2")) expect(client.getQueryData(key)).toEqual({ account: "2" });
  const left = client
    .getMutationCache()
    .getAll()
    .map(({ options }) => options.mutationKey);
  expect(left).toEqual(writes("2"));
  client.clear();
});
