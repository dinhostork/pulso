import { useFocusEffect, useNavigation, useRouter } from "expo-router";
import { usePreventRemove } from "expo-router/react-navigation";
import { useCallback, useRef, useState } from "react";
import {
  AccessibilityInfo,
  findNodeHandle,
  Platform,
  Pressable,
  StyleSheet,
  TextInput,
  View,
} from "react-native";

import { useMobileApi } from "@/api/MobileApiProvider";
import { ApiError } from "@/api/errors";
import type { Participation, PositionValue } from "@/api/types";
import { AppText } from "@/components/AppText";
import { Button } from "@/components/Button";
import { Icon } from "@/components/Icon";
import { Screen } from "@/components/Screen";
import { ErrorState, LoadingState } from "@/components/StatusState";
import { InvalidStoryLink } from "@/features/stories/StoryScreens";
import { DISPLAY_NAME_HREF, parseStoryId, storyOpinionsHref } from "@/navigation/routes";
import { useSession } from "@/session/SessionProvider";
import type { SessionAccount } from "@/session/types";
import { MIN_TOUCH_TARGET, radius, spacing, useTheme } from "@/theme";

import type { OpinionWriteFailure } from "./errors";
import { useDeparture, useInputStyle } from "./form";
import { newOpinionRequestId } from "./requestIds";
import { checkDiscussionText, type DiscussionTextError } from "./text";
import { useOpinionWrite, type OpinionIntent } from "./useOpinionWrite";
import { useStoryParticipation } from "./useStoryOpinions";
import { queryKeys } from "@/server-state/query";
import { useQueryClient } from "@tanstack/react-query";

const POSITIONS: [PositionValue, string][] = [
  ["SUPPORT", "Support"],
  ["OPPOSE", "Oppose"],
  ["PARTIAL", "Partly"],
  ["UNDECIDED", "Still forming a view"],
];

const TEXT_ERRORS: Record<DiscussionTextError, string> = {
  empty: "Write an argument.",
  too_long: "Keep your argument to 500 characters.",
  too_many_line_breaks: "Use no more than 20 line breaks.",
  disallowed_character: "Remove unsupported control characters.",
};

const DELETE_COPY =
  "Delete your Opinion? Your position on this Story will be withdrawn. Replies from others stay visible.";

function failureMessage(reason: OpinionWriteFailure, kind?: OpinionIntent["kind"]) {
  switch (reason) {
    case "conflict:revision_conflict":
      return "Your Opinion changed on another device. Reload to see the latest version.";
    case "conflict:opinion_not_open":
      return "Your Opinion is no longer open for editing. Reload to see its current state.";
    case "conflict:opinion_exists":
      return "You already have an Opinion on this Story. Reload to edit it.";
    case "conflict:idempotency_conflict":
      return "This publish request no longer matches. Discard this draft and start again.";
    case "unavailable":
      return "This Story is no longer available.";
    case "not_found":
      return "This Story or Opinion could not be found.";
    case "rate_limited":
      return "Too many requests. Wait before trying again.";
    case "forbidden":
      return "You can no longer make this change.";
    case "unconfirmed":
      return "Pulso could not confirm this change. Check your connection before trying again.";
    case "not_applied":
      return kind === "publish"
        ? "Not published."
        : kind === "delete"
          ? "Not deleted."
          : "Changes not saved.";
    default:
      return "Could not complete the change. Reload before trying again.";
  }
}

function Notice({ children }: { children: string }) {
  return (
    <AppText tone="danger" accessibilityRole="alert" accessibilityLiveRegion="assertive">
      {children}
    </AppText>
  );
}

function Composer({
  account,
  storyId,
  initial,
  confirmDelete,
}: {
  account: SessionAccount;
  storyId: string;
  initial: Participation;
  confirmDelete: boolean;
}) {
  const router = useRouter();
  const navigation = useNavigation();
  const { controller } = useSession();
  const api = useMobileApi();
  const cache = useQueryClient();
  const { colors } = useTheme();
  const inputStyle = useInputStyle();
  const { pending, write } = useOpinionWrite(account.id, storyId);
  const [base, setBase] = useState(initial);
  const existing = base.opinion?.state === "PUBLISHED" ? base.opinion : null;
  const [position, setPosition] = useState<PositionValue | null>(existing?.position ?? null);
  const [body, setBody] = useState(existing?.body ?? "");
  const [touched, setTouched] = useState(false);
  const [missingPosition, setMissingPosition] = useState(false);
  const [attempted, setAttempted] = useState(false);
  const [failure, setFailure] = useState<OpinionWriteFailure | null>(null);
  const [retry, setRetry] = useState<OpinionIntent | null>(null);
  const [deleting, setDeleting] = useState(
    confirmDelete &&
      (initial.opinion?.state === "PUBLISHED" || initial.opinion?.state === "REMOVED"),
  );
  const [reloading, setReloading] = useState(false);
  const [reloadError, setReloadError] = useState(false);
  const [discard, setDiscard] = useState<(() => void) | null>(null);
  const { leaving, depart } = useDeparture();
  const [forcedNameFor, setForcedNameFor] = useState<SessionAccount | null>(null);
  const nameOpenedFor = useRef<SessionAccount | null>(null);
  const argument = useRef<TextInput>(null);
  const firstRadio = useRef<View>(null);
  const publishIntent = useRef<Extract<OpinionIntent, { kind: "publish" }> | null>(null);
  const writeGuard = useRef(false);
  const text = checkDiscussionText(body);
  const busy = pending || reloading;
  const dirty = body !== (existing?.body ?? "") || position !== (existing?.position ?? null);
  const live = base.opinion;
  const removed = live?.state === "REMOVED";
  const unavailable = !base.story_available || failure === "unavailable" || failure === "not_found";
  const canDelete = live?.state === "PUBLISHED" || removed;
  const requiresName =
    !existing && !removed && (account.display_name === null || forcedNameFor === account);
  const needsReload =
    failure === "conflict:revision_conflict" ||
    failure === "conflict:opinion_not_open" ||
    failure === "conflict:opinion_exists" ||
    failure === "forbidden" ||
    (failure?.startsWith("conflict:") && failure !== "conflict:idempotency_conflict");
  const stranded = failure === "conflict:idempotency_conflict";
  const canWrite =
    !busy &&
    !retry &&
    !removed &&
    !unavailable &&
    !needsReload &&
    !stranded &&
    !deleting &&
    !discard;
  const leave = () => depart(() => router.dismissTo(storyOpinionsHref(storyId)));

  const openName = useCallback(() => {
    nameOpenedFor.current = account;
    router.push(DISPLAY_NAME_HREF);
  }, [account, router]);
  useFocusEffect(
    useCallback(() => {
      if (requiresName && !unavailable && nameOpenedFor.current !== account) openName();
    }, [account, openName, requiresName, unavailable]),
  );

  usePreventRemove(!leaving && (busy || dirty || retry !== null), ({ data }) => {
    if (busy || writeGuard.current) return;
    setDiscard(() => () => navigation.dispatch(data.action));
  });

  function adopt(latest: Participation) {
    const published = latest.opinion?.state === "PUBLISHED" ? latest.opinion : null;
    setBase(latest);
    setPosition(published?.position ?? null);
    setBody(published?.body ?? "");
    setFailure(null);
    setRetry(null);
    setDeleting(false);
    setTouched(false);
    setMissingPosition(false);
    setAttempted(false);
    publishIntent.current = null;
  }

  async function reload() {
    if (writeGuard.current) return;
    writeGuard.current = true;
    const epoch = controller.sessionEpoch();
    const key = queryKeys.participation(account.id, storyId);
    setReloading(true);
    setReloadError(false);
    try {
      const latest = await api.participation(storyId);
      if (controller.sessionEpoch() !== epoch) return;
      await cache.cancelQueries({ queryKey: key, exact: true });
      if (controller.sessionEpoch() !== epoch) return;
      cache.setQueryData(key, latest);
      adopt(latest);
    } catch (error) {
      if (controller.sessionEpoch() === epoch) {
        if (error instanceof ApiError && error.status === 404) setFailure("not_found");
        else setReloadError(true);
      }
    } finally {
      if (controller.sessionEpoch() === epoch) setReloading(false);
      writeGuard.current = false;
    }
  }

  async function perform(intent: OpinionIntent) {
    if (writeGuard.current) return;
    writeGuard.current = true;
    setAttempted(true);
    const epoch = controller.sessionEpoch();
    try {
      const result = await write(intent);
      if (!result || controller.sessionEpoch() !== epoch) return;
      setDeleting(false);
      if (result.kind === "saved") {
        leave();
        return;
      }
      if (result.reason === "session_changed") return;
      if (result.reason === "conflict:display_name_required") {
        setForcedNameFor(account);
        setFailure(null);
        openName();
        return;
      }
      if (
        result.reason === "conflict:opinion_exists" &&
        result.participation?.opinion?.state === "PUBLISHED"
      ) {
        adopt(result.participation);
        return;
      }
      if (result.reason === "conflict:opinion_not_open" && result.participation) {
        adopt(result.participation);
        if (result.participation.opinion?.state === "REMOVED") return;
      }
      setFailure(result.reason);
      setRetry(
        result.reason === "unconfirmed" ||
          result.reason === "not_applied" ||
          result.reason === "rate_limited"
          ? intent
          : null,
      );
    } finally {
      writeGuard.current = false;
    }
  }

  function focusFirstError() {
    if (position === null) {
      setMissingPosition(true);
      if (Platform.OS === "web") firstRadio.current?.focus();
      else {
        const node = findNodeHandle(firstRadio.current);
        if (node !== null) AccessibilityInfo.setAccessibilityFocus(node);
      }
    } else if (text.error) {
      setTouched(true);
      argument.current?.focus();
    }
  }

  function submit() {
    if (!canWrite || writeGuard.current) return;
    if (position === null || text.error) {
      focusFirstError();
      return;
    }
    if (requiresName) {
      openName();
      return;
    }
    if (existing) {
      void perform({
        kind: "edit",
        opinionId: existing.id,
        revision: existing.revision,
        position,
        body: text.text,
      });
    } else {
      const previous = publishIntent.current;
      const intent =
        previous?.body === text.text && previous.position === position
          ? previous
          : {
              kind: "publish" as const,
              requestId: newOpinionRequestId(),
              body: text.text,
              position,
            };
      publishIntent.current = intent;
      void perform(intent);
    }
  }

  function changeText(value: string) {
    const next = checkDiscussionText(value).codePoints;
    for (const threshold of [500, 450]) {
      if (text.codePoints < threshold && next >= threshold) {
        AccessibilityInfo.announceForAccessibility(
          threshold === 500 ? "500 character limit reached." : "450 characters. 50 remaining.",
        );
        break;
      }
    }
    setBody(value);
    setTouched(true);
  }

  const editable = canWrite;
  return (
    <Screen
      title={existing ? "Edit your Opinion" : removed ? "Your Opinion" : "Give your Opinion"}
      edges={["bottom", "left", "right"]}
    >
      {unavailable ? <Notice>This Story is no longer available.</Notice> : null}
      {removed ? <Notice>Your Opinion was removed. Delete it to post again.</Notice> : null}
      {!removed && !unavailable ? (
        <>
          <AppText>
            You have one Opinion per Story. Your position counts once, however much you write.
          </AppText>
          <AppText>Comment on the event, not on other people.</AppText>
          <AppText tone="secondary">
            Your argument may be grouped with similar opinions to help represent the main
            Perspectives in the community.
          </AppText>
          <View
            accessibilityRole="radiogroup"
            testID="opinion-position-group"
            accessibilityLabel="Your position"
            style={styles.group}
          >
            {POSITIONS.map(([value, label], index) => (
              <Pressable
                key={value}
                ref={index === 0 ? firstRadio : undefined}
                accessibilityRole="radio"
                accessibilityLabel={label}
                accessibilityState={{ checked: position === value, disabled: !editable }}
                disabled={!editable}
                onPress={() => {
                  setPosition(value);
                  setMissingPosition(false);
                }}
                style={[
                  styles.radio,
                  { borderColor: position === value ? colors.brandPrimary : colors.borderStrong },
                ]}
              >
                <Icon
                  color={position === value ? "brandPrimary" : "borderStrong"}
                  name={position === value ? "circle-dot" : "circle"}
                />
                <AppText style={styles.radioText}>{label}</AppText>
              </Pressable>
            ))}
          </View>
          {missingPosition ? <Notice>Choose a position.</Notice> : null}
          <TextInput
            accessibilityLabel="Your argument"
            multiline
            editable={editable}
            onChangeText={changeText}
            onBlur={() => {
              if (body) setTouched(true);
            }}
            onSubmitEditing={submit}
            ref={argument}
            value={body}
            style={[inputStyle, styles.argument]}
          />
          <AppText accessibilityLabel={`${text.codePoints} of 500 characters`} variant="caption">
            {text.codePoints} / 500
          </AppText>
          {touched && text.error ? <Notice>{TEXT_ERRORS[text.error]}</Notice> : null}
          {requiresName ? (
            <Button
              variant="secondary"
              label="Choose a display name"
              onPress={openName}
              disabled={busy}
            />
          ) : null}
          <Button
            label={existing ? "Save Opinion" : "Publish Opinion"}
            disabled={!canWrite || position === null || text.error !== null || requiresName}
            busy={pending}
            onPress={submit}
          />
        </>
      ) : null}
      {failure &&
      failure !== "session_changed" &&
      failure !== "unavailable" &&
      failure !== "not_found" ? (
        <Notice>{failureMessage(failure, retry?.kind)}</Notice>
      ) : null}
      {reloadError ? (
        <Notice>Could not reload your Opinion. Check your connection and try again.</Notice>
      ) : null}
      {needsReload ? (
        <Button label="Reload Opinion" onPress={() => void reload()} busy={reloading} />
      ) : null}
      {failure === "unconfirmed" && !retry && attempted ? (
        <Button label="Try reloading" onPress={() => void reload()} busy={reloading} />
      ) : null}
      {retry ? (
        <Button label="Try again" onPress={() => void perform(retry)} busy={pending} />
      ) : null}
      {retry || stranded ? (
        <Button label="Discard" variant="secondary" onPress={leave} disabled={busy} />
      ) : null}
      {canDelete && !deleting && !needsReload && !retry ? (
        <Button
          label="Delete Opinion"
          variant="secondary"
          onPress={() => setDeleting(true)}
          disabled={busy}
        />
      ) : null}
      {deleting && live ? (
        <View style={styles.group}>
          <Notice>{DELETE_COPY}</Notice>
          <Button
            label="Confirm deletion"
            onPress={() => void perform({ kind: "delete", opinionId: live.id })}
            busy={pending}
          />
          <Button
            label="Cancel deletion"
            variant="secondary"
            onPress={() => setDeleting(false)}
            disabled={busy}
          />
        </View>
      ) : null}
      {discard ? (
        <View style={styles.group}>
          <Notice>Leave and discard your unsaved changes?</Notice>
          <Button label="Discard changes" onPress={() => depart(discard)} />
          <Button label="Keep editing" variant="secondary" onPress={() => setDiscard(null)} />
        </View>
      ) : null}
      {unavailable || removed ? (
        <Button
          label="Back to Opinions"
          variant="link"
          onPress={() => router.dismissTo(storyOpinionsHref(storyId))}
          disabled={busy}
        />
      ) : null}
    </Screen>
  );
}

function LoadComposer({
  account,
  storyId,
  confirmDelete,
}: {
  account: SessionAccount;
  storyId: string;
  confirmDelete: boolean;
}) {
  const query = useStoryParticipation(account.id, storyId);
  if (query.data)
    return (
      <Composer
        account={account}
        storyId={storyId}
        initial={query.data}
        confirmDelete={confirmDelete}
      />
    );
  return (
    <Screen edges={["bottom", "left", "right"]}>
      {query.isError ? (
        <ErrorState
          title="Could not open the composer"
          message="Reload to check your participation on this Story."
          primary={{ label: "Try again", onPress: () => void query.refetch() }}
        />
      ) : (
        <LoadingState label="Loading your participation" />
      )}
    </Screen>
  );
}

export function OpinionComposerScreen({
  storyIdParam,
  confirmDelete = false,
}: {
  storyIdParam: unknown;
  confirmDelete?: boolean;
}) {
  const storyId = parseStoryId(storyIdParam);
  const { state, controller } = useSession();
  if (storyId === null) return <InvalidStoryLink />;
  if (state.status !== "authenticated") return null;
  return (
    <LoadComposer
      key={`${controller.sessionEpoch()}:${storyId}`}
      account={state.account}
      storyId={storyId}
      confirmDelete={confirmDelete}
    />
  );
}

const styles = StyleSheet.create({
  group: { gap: spacing[8] },
  radio: {
    borderWidth: 1,
    borderRadius: radius.md,
    minHeight: MIN_TOUCH_TARGET,
    padding: spacing[8],
    flexDirection: "row",
    alignItems: "center",
    gap: spacing[8],
  },
  radioText: { flexShrink: 1 },
  argument: { minHeight: 120, textAlignVertical: "top" },
});
