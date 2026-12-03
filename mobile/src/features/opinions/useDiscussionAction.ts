import { useMutation, useMutationState, useQueryClient } from "@tanstack/react-query";
import { useRef } from "react";

import { opinionWriteOptions } from "@/server-state/query";
import { useSession } from "@/session/SessionProvider";

export function useDiscussionAction<Result>(key: Parameters<typeof opinionWriteOptions>[0]) {
  const { controller } = useSession();
  const client = useQueryClient();
  const accountId = key[1];
  const task = useRef<(() => Promise<Result | null>) | null>(null);
  const mutation = useMutation({
    ...opinionWriteOptions(key),
    gcTime: 0,
    mutationFn: () => task.current?.() ?? Promise.resolve(null),
  });
  const pending =
    useMutationState({ filters: { mutationKey: key, exact: true, status: "pending" } }).length > 0;

  async function run(operation: (current: () => boolean) => Promise<Result>) {
    if (task.current || client.isMutating({ mutationKey: key, exact: true })) return null;
    const epoch = controller.sessionEpoch();
    const current = () => {
      const state = controller.snapshot();
      return (
        state.status === "authenticated" &&
        state.account.id === accountId &&
        controller.sessionEpoch() === epoch
      );
    };
    task.current = async () => {
      if (!current()) return null;
      const result = await operation(current);
      return current() ? result : null;
    };
    try {
      const result = await mutation.mutateAsync();
      return current() ? result : null;
    } finally {
      task.current = null;
    }
  }
  return { run, pending };
}
