import { render, screen } from "@testing-library/react-native";

import { decodeOpinion } from "@/api/decoders";
import { opinionCoreFixtures as f } from "@/test-utils/opinionFixtures";

import { OpinionCard } from "../OpinionCard";

it("announces position, relative time, edits and literal user text without linkifying it", async () => {
  const body = "**plain** https://example.test";
  const opinion = decodeOpinion({
    ...f.opinion,
    position: "SUPPORT",
    body,
    edited_at: f.opinion.created_at,
  });
  await render(
    <OpinionCard opinion={opinion} now={Date.parse(f.opinion.created_at) + 2 * 3600_000} />,
  );
  expect(screen.getByLabelText(`Ana Luz, supports, 2 hours ago, edited: ${body}`)).toBeTruthy();
  expect(screen.getByText(body)).toBeTruthy();
  expect(screen.getByText("0 say this represents them")).toBeTruthy();
  expect(screen.getByText("1 reply")).toBeTruthy();
  expect(screen.queryByRole("link")).toBeNull();
});

it.each([
  [1, "This Opinion was removed for breaking the community rules."],
  [2, "This Opinion was deleted."],
] as const)("announces tombstone %s without printing a mark count or author", async (i, text) => {
  await render(<OpinionCard opinion={decodeOpinion(f.opinionPage.results[i])} />);
  expect(screen.getByLabelText(text)).toBeTruthy();
  expect(screen.getByText("1 reply")).toBeTruthy();
  expect(screen.queryByText(/represents them/)).toBeNull();
  expect(screen.queryByText("Ana Luz")).toBeNull();
});
