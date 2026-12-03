import { createQueryClient, clearAccountServerState, queryKeys } from "@/server-state/query";
import { opinionCoreFixtures as f } from "@/test-utils/opinionFixtures";

import {
  applyConfirmedOpinion,
  applyConfirmedReplyReport,
  discussionReadMark,
  withConfirmedOpinion,
  withConfirmedReply,
} from "../opinionCache";

it("updates matching pages and overlays only confirmations newer than a read", async () => {
  const cache = createQueryClient();
  const original = f.opinion as Parameters<typeof withConfirmedOpinion>[3];
  const before = discussionReadMark();
  for (const account of ["1", "2"]) {
    cache.setQueryData(queryKeys.opinion(account, "29"), original);
    cache.setQueryData(queryKeys.opinions(account, "45", null), {
      pages: [{ ...f.opinionPage, results: [original] }],
      pageParams: [null],
    });
  }
  applyConfirmedOpinion(cache, "1", original, {
    represents: { count: 9, selected: true, outdated: false },
  });
  const after = discussionReadMark();
  applyConfirmedOpinion(cache, "1", original, { reported: true });
  expect(cache.getQueryData(queryKeys.opinion("1", "29"))).toMatchObject({
    represents_count: 9,
    viewer: { reported: true, represents_me: true },
  });
  expect(cache.getQueryData(queryKeys.opinions("1", "45", null))).toMatchObject({
    pages: [{ results: [{ represents_count: 9 }] }],
  });
  expect(cache.getQueryData(queryKeys.opinion("2", "29"))).toBe(original);
  expect(withConfirmedOpinion(cache, "1", before, original)).toMatchObject({
    represents_count: 9,
    viewer: { reported: true },
  });
  expect(withConfirmedOpinion(cache, "1", after, original)).toMatchObject({
    represents_count: original.represents_count,
    viewer: { reported: true },
  });
  expect(withConfirmedOpinion(cache, "2", before, original)).toBe(original);
  await clearAccountServerState(cache, "1");
  expect(withConfirmedOpinion(cache, "1", before, original)).toBe(original);
  cache.clear();
});

it("does not resurrect a tombstone and keeps reply report acknowledgements account-private", () => {
  const cache = createQueryClient();
  const before = discussionReadMark();
  const row = f.replyPage.results[0] as Parameters<typeof withConfirmedReply>[3];
  const tombstone = f.opinionPage.results[1] as Parameters<typeof withConfirmedOpinion>[3];
  applyConfirmedOpinion(cache, "1", f.opinion as Parameters<typeof applyConfirmedOpinion>[2], {
    reported: true,
  });
  applyConfirmedReplyReport(cache, "1", "29", row.id);
  expect(withConfirmedOpinion(cache, "1", before, tombstone)).toEqual(tombstone);
  expect(withConfirmedReply(cache, "1", before, row).viewer.reported).toBe(true);
  expect(withConfirmedReply(cache, "2", before, row)).toBe(row);
  cache.clear();
});
