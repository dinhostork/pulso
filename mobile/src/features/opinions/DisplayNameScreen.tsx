import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "expo-router";
import { useRef, useState } from "react";
import { TextInput } from "react-native";

import { ApiError } from "@/api/errors";
import { useMobileApi } from "@/api/MobileApiProvider";
import { AppText } from "@/components/AppText";
import { Button } from "@/components/Button";
import { Screen } from "@/components/Screen";
import { FEED_HREF } from "@/navigation/routes";
import { opinionWriteOptions, queryKeys } from "@/server-state/query";
import { useSession } from "@/session/SessionProvider";

import { useInputStyle, useStayDuringWrite } from "./form";

function DisplayNameForm({ accountId }: { accountId: string }) {
  const api = useMobileApi();
  const { controller } = useSession();
  const client = useQueryClient();
  const router = useRouter();
  const snapshot = controller.snapshot();
  const [value, setValue] = useState(
    snapshot.status === "authenticated" ? (snapshot.account.display_name ?? "") : "",
  );
  const [error, setError] = useState("");
  const task = useRef<(() => Promise<boolean>) | null>(null);
  const key = queryKeys.profileWrite(accountId);
  const mutation = useMutation({
    ...opinionWriteOptions(key),
    gcTime: 0,
    mutationFn: () => task.current?.() ?? Promise.resolve(false),
  });
  const leave = useStayDuringWrite(mutation.isPending);
  const style = useInputStyle();
  async function save() {
    if (task.current || client.isMutating({ mutationKey: key, exact: true }) || !value.trim())
      return;
    const epoch = controller.sessionEpoch();
    const name = value;
    setError("");
    task.current = async () => {
      if (controller.sessionEpoch() !== epoch) return false;
      const account = await api.updateDisplayName(name);
      if (controller.sessionEpoch() !== epoch) return false;
      if (account.display_name === null) throw new ApiError("malformed_dto", "profile.update");
      return controller.applyConfirmedProfile(account, epoch);
    };
    try {
      if (await mutation.mutateAsync())
        leave(() => (router.canGoBack() ? router.back() : router.replace(FEED_HREF)));
    } catch (cause) {
      if (controller.sessionEpoch() !== epoch) return;
      setError(
        cause instanceof ApiError && cause.status === 429
          ? "Too many attempts. Wait before trying again."
          : cause instanceof ApiError && cause.fields?.display_name?.[0]
            ? cause.fields.display_name[0]
            : "Could not confirm your display name. Check your connection and try again.",
      );
    } finally {
      task.current = null;
    }
  }
  return (
    <Screen title="Choose a display name" edges={["bottom", "left", "right"]}>
      <AppText>
        This name is public beside your Opinions and replies. It does not have to be your real name.
      </AppText>
      <TextInput
        accessibilityLabel="Display name"
        autoCapitalize="words"
        editable={!mutation.isPending}
        onChangeText={(text) => {
          setValue(text);
          setError("");
        }}
        onSubmitEditing={() => void save()}
        style={style}
        value={value}
      />
      {error ? (
        <AppText tone="danger" accessibilityRole="alert" accessibilityLiveRegion="assertive">
          {error}
        </AppText>
      ) : null}
      <Button
        label="Save display name"
        onPress={() => void save()}
        busy={mutation.isPending}
        disabled={!value.trim()}
      />
    </Screen>
  );
}

export function DisplayNameScreen() {
  const { state, controller } = useSession();
  if (state.status !== "authenticated") return null;
  return <DisplayNameForm key={controller.sessionEpoch()} accountId={state.account.id} />;
}
