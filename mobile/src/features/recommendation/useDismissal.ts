import { useQueryClient } from "@tanstack/react-query";

import { useMobileApi } from "@/api/MobileApiProvider";
import { useDiscussionAction } from "@/features/opinions/useDiscussionAction";
import { queryKeys } from "@/server-state/query";

import { setDismissal, type DismissalPhase } from "./forYouState";

/**
 * "Not interested" and its undo for one Story, one write at a time. The card
 * hides before the server answers and returns if the write fails. A failed
 * response may still have reached the server; repeating either write is safe.
 */
export function useDismissal(accountId: string, storyId: string) {
  const api = useMobileApi();
  const client = useQueryClient();
  const { run } = useDiscussionAction<void>(queryKeys.dismissalWrite(accountId, storyId));

  function write(
    request: () => Promise<unknown>,
    phases: { during: DismissalPhase; confirmed: DismissalPhase | null; failed: DismissalPhase },
  ) {
    void run(async (current) => {
      setDismissal(client, accountId, storyId, phases.during);
      let outcome = phases.confirmed;
      try {
        await request();
      } catch {
        outcome = phases.failed;
      }
      if (current()) setDismissal(client, accountId, storyId, outcome);
    });
  }

  return {
    dismiss: () =>
      write(() => api.dismissStory(storyId), {
        during: "dismissing",
        confirmed: "dismissed",
        failed: "not_dismissed",
      }),
    undo: () =>
      write(() => api.undoDismissal(storyId), {
        during: "undoing",
        confirmed: null,
        failed: "not_undone",
      }),
  };
}
