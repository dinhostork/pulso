import { randomUUID } from "expo-crypto";

/** Generate once for an intent and retain it when retrying that same intent. */
export function newOpinionRequestId(): string {
  return randomUUID();
}
