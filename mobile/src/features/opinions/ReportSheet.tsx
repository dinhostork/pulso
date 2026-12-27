import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Modal, Pressable, StyleSheet, View } from "react-native";

import { ApiError } from "@/api/errors";
import { useMobileApi } from "@/api/MobileApiProvider";
import type { ReportReason } from "@/api/types";
import { AppText } from "@/components/AppText";
import { Button } from "@/components/Button";
import { Icon } from "@/components/Icon";
import { Screen } from "@/components/Screen";
import { queryKeys } from "@/server-state/query";
import { MIN_TOUCH_TARGET, radius, spacing, useTheme } from "@/theme";

import { classifyOpinionWriteFailure, type OpinionWriteFailure } from "./errors";
import { applyConfirmedOpinion, applyConfirmedReplyReport } from "./opinionCache";
import { useDiscussionAction } from "./useDiscussionAction";

export type ReportTarget =
  | { kind: "opinion"; id: string; story_id: string; reported: boolean }
  | { kind: "reply"; id: string; opinionId: string; reported: boolean };

const REASONS: [ReportReason, string][] = [
  ["SPAM", "Spam"],
  ["HARASSMENT", "Harassment"],
  ["HATE", "Hate"],
  ["VIOLENCE", "Violence or threats"],
  ["SEXUAL_CONTENT", "Sexual content"],
  ["PRIVATE_INFORMATION", "Private information"],
  ["OTHER", "Something else"],
];

function copy(reason: OpinionWriteFailure) {
  switch (reason) {
    case "rate_limited":
      return "Too many reports. Wait before trying again.";
    case "unavailable":
      return "This Story is no longer available.";
    case "not_found":
    case "conflict:content_not_open":
      return "This content can no longer be reported.";
    case "forbidden":
    case "conflict:own_content":
      return "You cannot report this content.";
    case "unconfirmed":
      return "Pulso could not confirm your report. Try again using the same reason.";
    default:
      return "Could not send your report. Try again.";
  }
}

export function ReportSheet({
  accountId,
  target,
  close,
  refresh,
}: {
  accountId: string;
  target: ReportTarget;
  close: () => void;
  refresh: () => Promise<unknown>;
}) {
  const api = useMobileApi();
  const cache = useQueryClient();
  const { colors } = useTheme();
  const [reason, setReason] = useState<ReportReason | null>(null);
  const [failure, setFailure] = useState<OpinionWriteFailure | null>(null);
  const [confirmation, setConfirmation] = useState<"sent" | "unchanged" | null>(null);
  const { pending, run } = useDiscussionAction<
    { reason: OpinionWriteFailure } | { saved: true; matches: boolean }
  >(queryKeys.reportWrite(accountId, target.kind, target.id));
  const closed =
    failure === "unavailable" ||
    failure === "not_found" ||
    failure === "conflict:content_not_open" ||
    failure === "forbidden" ||
    failure === "conflict:own_content";
  async function send() {
    if (reason === null || closed) return;
    const intended = reason;
    const result = await run(async (current) => {
      setFailure(null);
      try {
        const saved =
          target.kind === "opinion"
            ? await api.reportOpinion(target.id, intended)
            : await api.reportReply(target.id, intended);
        if (saved.target.id !== target.id || saved.target.kind !== target.kind)
          throw new ApiError("malformed_dto", "report");
        if (current()) {
          if (target.kind === "opinion")
            applyConfirmedOpinion(cache, accountId, target, { reported: true });
          else applyConfirmedReplyReport(cache, accountId, target.opinionId, target.id);
        }
        return { saved: true as const, matches: saved.reason === intended };
      } catch (error) {
        return { reason: classifyOpinionWriteFailure(error) };
      }
    });
    if (!result) return;
    if ("saved" in result) setConfirmation(result.matches ? "sent" : "unchanged");
    else {
      setFailure(result.reason);
    }
  }

  function dismiss() {
    if (pending) return;
    close();
    if (
      failure === "conflict:content_not_open" ||
      failure === "unavailable" ||
      failure === "not_found"
    )
      void refresh();
  }

  return (
    <Modal visible animationType="none" presentationStyle="pageSheet" onRequestClose={dismiss}>
      <View style={styles.fill} accessibilityViewIsModal>
        <Screen title={target.kind === "opinion" ? "Report Opinion" : "Report reply"}>
          {target.reported || confirmation ? <AppText>You reported this</AppText> : null}
          {confirmation ? (
            <AppText accessibilityLiveRegion="polite">
              {confirmation === "sent"
                ? "Thanks. Pulso's team will review it."
                : "This report is already closed. Its reason was not changed."}
            </AppText>
          ) : !closed ? (
            <>
              <AppText>Your report is private. Choose a reason.</AppText>
              <View
                accessibilityRole="radiogroup"
                accessibilityLabel="Report reason"
                style={styles.options}
              >
                {REASONS.map(([value, label]) => (
                  <Pressable
                    key={value}
                    accessibilityRole="radio"
                    accessibilityLabel={label}
                    accessibilityState={{ checked: reason === value, disabled: pending }}
                    disabled={pending}
                    onPress={() => {
                      setReason(value);
                      setFailure(null);
                    }}
                    style={[
                      styles.option,
                      { borderColor: reason === value ? colors.brandPrimary : colors.borderStrong },
                    ]}
                  >
                    <Icon
                      color={reason === value ? "brandPrimary" : "borderStrong"}
                      name={reason === value ? "circle-dot" : "circle"}
                    />
                    <AppText style={styles.optionText}>{label}</AppText>
                  </Pressable>
                ))}
              </View>
              <Button
                label={failure ? "Try again" : target.reported ? "Update report" : "Send report"}
                onPress={() => void send()}
                disabled={reason === null}
                busy={pending}
              />
            </>
          ) : null}
          {failure ? (
            <AppText tone="danger" accessibilityRole="alert" accessibilityLiveRegion="assertive">
              {copy(failure)}
            </AppText>
          ) : null}
          <Button
            label={confirmation || closed ? "Done" : "Cancel"}
            onPress={dismiss}
            variant="secondary"
            disabled={pending}
          />
        </Screen>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  options: { gap: spacing[4] },
  option: {
    minHeight: MIN_TOUCH_TARGET,
    flexDirection: "row",
    alignItems: "center",
    gap: spacing[8],
    paddingHorizontal: spacing[8],
    borderWidth: 1,
    borderRadius: radius.md,
  },
  optionText: { flexShrink: 1 },
});
