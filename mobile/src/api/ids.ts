/** Match the product API's positive bigint ID format without Number coercion. */
export function isProductId(value: unknown): value is string {
  // The explicit end assertion also rejects a trailing newline; JS's '$'
  // alone can match before the last line terminator.
  return (
    typeof value === "string" &&
    value.length <= 19 &&
    /^[1-9][0-9]*(?![\s\S])/.test(value) &&
    (value.length < 19 || value <= "9223372036854775807")
  );
}
