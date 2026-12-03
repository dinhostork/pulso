export const MAX_DISCUSSION_CODE_POINTS = 500;
export const MAX_DISCUSSION_LINE_BREAKS = 20;

// Match Python str.strip(): ECMAScript trim() also strips BOM and does not
// strip NEL; reject control characters before trimming as the server does.
const EDGE_WHITESPACE = /^[\p{White_Space}]+|[\p{White_Space}]+$/gu;

export type DiscussionTextError =
  "empty" | "too_long" | "too_many_line_breaks" | "disallowed_character";

export function checkDiscussionText(input: string): {
  text: string;
  codePoints: number;
  lineBreaks: number;
  error: DiscussionTextError | null;
} {
  const normalized = input.replace(/\r\n?/g, "\n").normalize("NFC");
  const disallowed = Array.from(normalized).some((char) => {
    const code = char.codePointAt(0)!;
    return (
      (code < 32 && char !== "\n") ||
      (code >= 0x7f && code <= 0x9f) ||
      (code >= 0x202a && code <= 0x202e) ||
      (code >= 0x2066 && code <= 0x2069) ||
      (code >= 0xd800 && code <= 0xdfff)
    );
  });
  const text = normalized.replace(EDGE_WHITESPACE, "");
  const codePoints = Array.from(text).length;
  const lineBreaks = text.split("\n").length - 1;
  const error = disallowed
    ? "disallowed_character"
    : codePoints === 0
      ? "empty"
      : codePoints > MAX_DISCUSSION_CODE_POINTS
        ? "too_long"
        : lineBreaks > MAX_DISCUSSION_LINE_BREAKS
          ? "too_many_line_breaks"
          : null;
  return { text, codePoints, lineBreaks, error };
}
