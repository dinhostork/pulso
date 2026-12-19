import { isProductId } from "@/api/ids";

const PROTECTED_RETURN_ROUTE = /^\/stories\/([^/]+)(?:\/(?:sources|opinions|pulse))?(?![\s\S])/;

const OPINION_THREAD = /^\/opinions\/([^/]+)(?![\s\S])/;

export function validatedPendingReturnRoute(value: unknown): string | null {
  if (typeof value !== "string" || value.length > 256) return null;
  if (
    value.startsWith("//") ||
    value.includes(":") ||
    value.includes("\\") ||
    value.includes("..") ||
    /%2f|%5c|%2e/i.test(value)
  ) {
    return null;
  }
  const id = (PROTECTED_RETURN_ROUTE.exec(value) ?? OPINION_THREAD.exec(value))?.[1];
  return isProductId(id) ? value : null;
}
