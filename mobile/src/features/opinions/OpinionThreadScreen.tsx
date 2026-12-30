import { useRouter } from "expo-router";
import { useRef, useState } from "react";
import {
  AccessibilityInfo,
  FlatList,
  KeyboardAvoidingView,
  Platform,
  StyleSheet,
  TextInput,
  View,
} from "react-native";

import { ApiError } from "@/api/errors";
import { isProductId } from "@/api/ids";
import type { Reply } from "@/api/types";
import { AppText } from "@/components/AppText";
import { Button } from "@/components/Button";
import { Screen } from "@/components/Screen";
import { SectionHeading } from "@/components/SectionHeading";
import { EmptyState, ErrorNotice, ErrorState, LoadingState } from "@/components/StatusState";
import { DISPLAY_NAME_HREF, FEED_HREF } from "@/navigation/routes";
import { useSession } from "@/session/SessionProvider";
import type { SessionAccount } from "@/session/types";
import { spacing } from "@/theme";

import type { OpinionWriteFailure } from "./errors";
import { useInputStyle } from "./form";
import { OpinionCard } from "./OpinionCard";
import { ReplyCard } from "./ReplyCard";
import { newOpinionRequestId } from "./requestIds";
import { checkDiscussionText, type DiscussionTextError } from "./text";
import { useOpinionThread } from "./useOpinionThread";
import { useReplyWrite, type ReplyIntent } from "./useReplyWrite";

const EDGES = ["bottom", "left", "right"] as const;
const TEXT_ERROR: Record<DiscussionTextError, string> = {
  empty: "Write a reply.",
  too_long: "Keep your reply to 500 characters.",
  too_many_line_breaks: "Use no more than 20 line breaks.",
  disallowed_character: "Remove unsupported control characters.",
};

function Notice({ children }: { children: string }) {
  return (
    <AppText tone="danger" accessibilityRole="alert" accessibilityLiveRegion="assertive">
      {children}
    </AppText>
  );
}

function writeMessage(failure: OpinionWriteFailure, kind?: ReplyIntent["kind"]) {
  switch (failure) {
    case "conflict:revision_conflict":
      return "Your reply changed on another device. Reload before editing again.";
    case "conflict:reply_not_open":
      return "This reply is no longer open for editing.";
    case "conflict:opinion_not_open":
      return "This Opinion no longer accepts new replies.";
    case "conflict:idempotency_conflict":
      return "This send no longer matches. Discard it and start again.";
    case "unconfirmed":
      return "Pulso could not confirm this change. Check your connection before trying again.";
    case "not_applied":
      return kind === "send"
        ? "Not sent."
        : kind === "delete"
          ? "Not deleted."
          : "Changes not saved.";
    case "rate_limited":
      return "Too many requests. Wait before trying again.";
    case "forbidden":
      return "You can no longer change this reply.";
    case "not_found":
      return "This Opinion or reply is no longer available.";
    case "unavailable":
      return "This Story is no longer available.";
    default:
      return "Could not complete the change. Reload this conversation.";
  }
}

function isStatus(value: unknown, code: number) {
  return value instanceof ApiError && value.status === code;
}

function Thread({ account, opinionId }: { account: SessionAccount; opinionId: string }) {
  const router = useRouter();
  const { controller } = useSession();
  const inputStyle = useInputStyle();
  const thread = useOpinionThread(account.id, opinionId);
  const { pending, write } = useReplyWrite(account.id, opinionId);
  const list = useRef<FlatList<Reply>>(null);
  const input = useRef<TextInput>(null);
  const action = useRef(false);
  const [body, setBody] = useState("");
  const [editing, setEditing] = useState<Reply | null>(null);
  const [deleting, setDeleting] = useState<Reply | null>(null);
  const [retry, setRetry] = useState<ReplyIntent | null>(null);
  const [failure, setFailure] = useState<OpinionWriteFailure | null>(null);
  const [nameRequiredFor, setNameRequiredFor] = useState<SessionAccount | null>(null);
  const draft = useRef<Extract<ReplyIntent, { kind: "send" }> | null>(null);
  const text = checkDiscussionText(body);
  const parent = thread.header.data;
  const busy = pending || thread.refreshing;
  const errors = [thread.header.error, thread.replies.error, thread.refreshError];
  const archived = failure === "unavailable" || errors.some((error) => isStatus(error, 410));
  const gone = !archived && errors.some((error) => isStatus(error, 404));
  const closed = parent?.state !== "PUBLISHED" || failure === "conflict:opinion_not_open";
  const requiresName = nameRequiredFor === account || account.display_name === null;
  const needsReload =
    failure === "conflict:revision_conflict" || failure === "conflict:reply_not_open";
  const conflictedId = failure === "conflict:idempotency_conflict";
  const showForm =
    !archived &&
    !gone &&
    (!closed || editing !== null) &&
    parent !== undefined &&
    thread.replies.data !== undefined;
  const back = () => (router.canGoBack() ? router.back() : router.replace(FEED_HREF));
  const chooseName = () => router.push(DISPLAY_NAME_HREF);

  function clearDraft() {
    setEditing(null);
    setDeleting(null);
    setBody("");
    setRetry(null);
    setFailure(null);
    draft.current = null;
  }

  async function perform(intent: ReplyIntent) {
    if (action.current || busy || thread.isRefreshing()) return;
    action.current = true;
    const epoch = controller.sessionEpoch();
    try {
      const result = await write(intent);
      if (!result || controller.sessionEpoch() !== epoch) return;
      setDeleting(null);
      if (result.kind === "saved") {
        clearDraft();
        return;
      }
      if (result.reason === "session_changed") return;
      if (result.reason === "conflict:display_name_required") {
        setNameRequiredFor(account);
        chooseName();
        return;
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
      action.current = false;
    }
  }

  function submit() {
    if (!showForm || busy || text.error || retry || needsReload || conflictedId) return;
    if (editing) {
      void perform({ kind: "edit", id: editing.id, revision: editing.revision, body: text.text });
      return;
    }
    if (closed) return;
    if (requiresName) {
      chooseName();
      return;
    }
    const intent =
      draft.current?.body === text.text
        ? draft.current
        : { kind: "send" as const, requestId: newOpinionRequestId(), body: text.text };
    draft.current = intent;
    void perform(intent);
  }

  function updateBody(next: string) {
    const count = checkDiscussionText(next).codePoints;
    if (text.codePoints < 500 && count >= 500)
      AccessibilityInfo.announceForAccessibility("500 character limit reached.");
    else if (text.codePoints < 450 && count >= 450)
      AccessibilityInfo.announceForAccessibility("450 characters. 50 remaining.");
    setBody(next);
  }

  async function reload() {
    if (busy || action.current) return;
    if (await thread.refresh()) {
      if (needsReload) clearDraft();
      else if (!retry) setFailure(null);
    }
  }

  if (gone)
    return (
      <Screen edges={[...EDGES]}>
        <ErrorState
          icon="info"
          title="Opinion not found"
          message="This Opinion is no longer available."
          primary={{ label: "Go back", onPress: back }}
        />
      </Screen>
    );
  const footer = (
    <View style={styles.section}>
      {thread.capped ? (
        <ErrorNotice
          message="You reached the 10-page limit. Refresh to start a new reply list."
          primary={{ label: "Refresh replies", onPress: () => void reload() }}
        />
      ) : thread.replies.isFetchingNextPage ? (
        <LoadingState label="Loading newer replies" />
      ) : thread.replies.isFetchNextPageError ? (
        isStatus(thread.replies.error, 400) &&
        (thread.replies.error as ApiError).code === "invalid_cursor" ? (
          <ErrorNotice
            message="This reply list has expired."
            primary={{ label: "Refresh replies", onPress: () => void reload() }}
          />
        ) : (
          <ErrorNotice
            message="Could not load newer replies."
            primary={{ label: "Retry newer replies", onPress: thread.loadMore }}
          />
        )
      ) : thread.replies.hasNextPage ? (
        <Button
          label="Load newer replies"
          onPress={thread.loadMore}
          busy={busy}
          variant="secondary"
        />
      ) : thread.replies.data && thread.hasUnseen ? (
        <Button
          label="Load newer replies"
          onPress={() => void reload()}
          busy={busy}
          variant="secondary"
        />
      ) : thread.rows.length ? (
        <AppText tone="secondary">You’ve reached the newest replies.</AppText>
      ) : null}
    </View>
  );

  const actionsDisabled = busy || retry !== null || deleting !== null || needsReload;
  return (
    <Screen edges={[...EDGES]} scroll={false}>
      <KeyboardAvoidingView
        style={styles.fill}
        behavior={Platform.OS === "ios" ? "padding" : "height"}
      >
        <FlatList
          ref={list}
          testID="opinion-thread-replies"
          keyboardShouldPersistTaps="handled"
          contentContainerStyle={styles.list}
          data={archived ? thread.rows.filter((reply) => reply.viewer.is_author) : thread.rows}
          keyExtractor={(reply) => reply.id}
          refreshing={thread.refreshing}
          onRefresh={busy ? undefined : () => void reload()}
          ListHeaderComponent={
            <View style={styles.section}>
              <AppText variant="screenTitle">Opinion and replies</AppText>
              {archived ? (
                <Notice>This Story is no longer available.</Notice>
              ) : parent ? (
                <OpinionCard
                  opinion={parent}
                  controls={{ accountId: account.id, refresh: reload }}
                />
              ) : thread.header.isError ? (
                <ErrorNotice
                  message="Could not open this Opinion."
                  primary={{ label: "Try again", onPress: () => void reload() }}
                />
              ) : (
                <LoadingState label="Loading Opinion" />
              )}
              {!archived && thread.refreshError ? (
                <Notice>Could not refresh the conversation. Try again.</Notice>
              ) : null}
              <SectionHeading>Replies</SectionHeading>
            </View>
          }
          ListEmptyComponent={
            archived ? null : thread.replies.isPending ? (
              <LoadingState label="Loading replies" />
            ) : thread.replies.isError ? (
              <ErrorState
                message="Could not load replies."
                primary={{ label: "Try again", onPress: () => void reload() }}
              />
            ) : (
              <EmptyState icon="message-circle" title="No replies yet" />
            )
          }
          renderItem={({ item }) => (
            <ReplyCard
              reply={item}
              disabled={actionsDisabled}
              hideBody={archived}
              refresh={reload}
              onEdit={
                !archived
                  ? () => {
                      setEditing(item);
                      setBody(item.body);
                      setFailure(null);
                      draft.current = null;
                      list.current?.scrollToEnd({ animated: false });
                    }
                  : undefined
              }
              onDelete={() => setDeleting(item)}
            />
          )}
          ListFooterComponent={archived ? null : footer}
        />
        <View style={styles.section}>
          {parent && closed && !archived ? (
            <AppText accessibilityLiveRegion="polite" tone="secondary">
              Replies are closed.
            </AppText>
          ) : null}
          {deleting ? (
            <>
              <Notice>Delete your reply? It will be removed from this conversation.</Notice>
              <Button
                label="Confirm reply deletion"
                onPress={() => void perform({ kind: "delete", id: deleting.id })}
                busy={pending}
              />
              <Button
                label="Cancel deletion"
                onPress={() => setDeleting(null)}
                variant="secondary"
                disabled={busy}
              />
            </>
          ) : null}
          {failure && failure !== "unavailable" && failure !== "session_changed" ? (
            <Notice>{writeMessage(failure, retry?.kind)}</Notice>
          ) : null}
          {retry &&
          (retry.kind === "delete" || ((!closed || retry.kind === "edit") && !archived)) ? (
            <Button label="Try again" onPress={() => void perform(retry)} busy={pending} />
          ) : null}
          {retry || conflictedId ? (
            <Button label="Discard" variant="secondary" onPress={clearDraft} disabled={busy} />
          ) : null}
          {needsReload ? (
            <Button label="Reload replies" onPress={() => void reload()} busy={busy} />
          ) : null}
          {showForm && !deleting ? (
            <>
              {editing ? <AppText variant="label">Edit your reply</AppText> : null}
              <TextInput
                accessibilityLabel={editing ? "Edit your reply" : "Write a reply"}
                ref={input}
                style={[inputStyle, styles.argument]}
                value={body}
                multiline
                editable={!busy && !retry && !needsReload && !conflictedId}
                onChangeText={updateBody}
              />
              <AppText
                variant="caption"
                accessibilityLabel={`${text.codePoints} of 500 characters`}
              >
                {text.codePoints} / 500
              </AppText>
              {body && text.error ? <Notice>{TEXT_ERROR[text.error]}</Notice> : null}
              {!retry && !conflictedId ? (
                <Button
                  label={
                    editing ? "Save reply" : requiresName ? "Choose a display name" : "Send reply"
                  }
                  onPress={!editing && requiresName ? chooseName : submit}
                  busy={pending}
                  disabled={
                    busy ||
                    needsReload ||
                    ((editing !== null || !requiresName) && text.error !== null)
                  }
                />
              ) : null}
              {editing && !retry ? (
                <Button
                  label="Cancel editing"
                  onPress={clearDraft}
                  variant="secondary"
                  disabled={busy}
                />
              ) : null}
            </>
          ) : null}
          {archived ? (
            <Button label="Go back" onPress={back} variant="link" disabled={busy} />
          ) : null}
        </View>
      </KeyboardAvoidingView>
    </Screen>
  );
}

export function OpinionThreadScreen({ opinionIdParam }: { opinionIdParam: unknown }) {
  const router = useRouter();
  const { controller, state } = useSession();
  if (!isProductId(opinionIdParam))
    return (
      <Screen edges={[...EDGES]}>
        <ErrorState
          icon="info"
          title="Invalid Opinion link"
          message="This Opinion link is not valid."
          primary={{ label: "Go to Feed", onPress: () => router.replace(FEED_HREF) }}
        />
      </Screen>
    );
  if (state.status !== "authenticated") return null;
  return (
    <Thread
      key={`${controller.sessionEpoch()}:${opinionIdParam}`}
      account={state.account}
      opinionId={opinionIdParam}
    />
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1, gap: spacing[8] },
  list: { gap: spacing[8] },
  section: { gap: spacing[8] },
  argument: { minHeight: 56, maxHeight: 104, textAlignVertical: "top" },
});
