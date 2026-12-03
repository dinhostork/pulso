import {
  clearAccountServerState,
  createQueryClient,
  opinionWriteOptions,
  queryKeys,
} from "./query";

it("separates all Opinion reads and writes by account and drops only the departing account", async () => {
  const client = createQueryClient();
  client.setDefaultOptions({ mutations: { gcTime: Infinity } });
  for (const account of ["1", "2"]) {
    const query = [
      queryKeys.opinions(account, "45", null),
      queryKeys.opinions(account, "45", "SUPPORT"),
      queryKeys.participation(account, "45"),
      queryKeys.opinion(account, "29"),
      queryKeys.replies(account, "29"),
    ];
    for (const key of query) client.setQueryData(key, { account });
    const admin = [
      queryKeys.opinionWrite(account, "45"),
      queryKeys.replyWrite(account, "29"),
      queryKeys.representsMeWrite(account, "29"),
      queryKeys.reportWrite(account, "opinion", "29"),
      queryKeys.reportWrite(account, "reply", "29"),
      queryKeys.profileWrite(account),
    ];
    for (const key of admin) {
      const options = opinionWriteOptions(key);
      expect(options.retry).toBe(false);
      expect(options.networkMode).toBe("always");
      expect(options.scope.id).toBe(key.join(":"));
      client.getMutationCache().build(client, options);
    }
  }
  await clearAccountServerState(client, "1");
  expect(client.getQueryCache().findAll({ queryKey: queryKeys.account("1") })).toHaveLength(0);
  expect(client.getMutationCache().findAll({ mutationKey: queryKeys.account("1") })).toHaveLength(
    0,
  );
  expect(client.getQueryCache().findAll({ queryKey: queryKeys.account("2") })).toHaveLength(5);
  expect(client.getMutationCache().findAll({ mutationKey: queryKeys.account("2") })).toHaveLength(
    6,
  );
  client.clear();
});

it("rejects malformed account IDs before a numeric key can escape account cleanup", () => {
  expect(() => queryKeys.opinions(1 as unknown as string, "45", null)).toThrow(TypeError);
  expect(() => queryKeys.opinion("1\n", "29")).toThrow(TypeError);
  expect(queryKeys.opinion("1", "9007199254740993")).toEqual([
    "account",
    "1",
    "opinion",
    "9007199254740993",
  ]);
});
