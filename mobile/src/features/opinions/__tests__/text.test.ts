import { checkDiscussionText } from "../text";
import { newOpinionRequestId } from "../requestIds";

jest.mock("expo-crypto", () => ({
  randomUUID: () => jest.requireActual("node:crypto").randomUUID(),
}));

it("normalizes NFC and CRLF and counts Unicode points, including ZWJ", () => {
  expect(checkDiscussionText("  Cafe\u0301\r\n👩‍💻\rOK  ")).toEqual({
    text: "Café\n👩‍💻\nOK",
    codePoints: 11,
    lineBreaks: 2,
    error: null,
  });
  expect(checkDiscussionText("אב\u200e").error).toBeNull();
});

it.each([
  ["", "empty"],
  ["\n  \n", "empty"],
  ["x".repeat(501), "too_long"],
  ["x\n".repeat(21) + "y", "too_many_line_breaks"],
  ["A\tB", "disallowed_character"],
  ["a\x00b", "disallowed_character"],
  ["\u0085a", "disallowed_character"],
  ["a\u202eb", "disallowed_character"],
  ["a\u2066b", "disallowed_character"],
  ["a\ud800b", "disallowed_character"],
])("matches the server limit or rejected character rule", (input, error) => {
  expect(checkDiscussionText(input).error).toBe(error);
});

it("accepts 500 code points and 20 line breaks; creates unique request IDs", () => {
  expect(checkDiscussionText("😃".repeat(500)).error).toBeNull();
  expect(checkDiscussionText("x\n".repeat(20) + "y").error).toBeNull();
  const a = newOpinionRequestId();
  expect(a).toMatch(/^[a-f0-9-]{36}$/);
  expect(newOpinionRequestId()).not.toBe(a);
});
