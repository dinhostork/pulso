import { StyleSheet, View } from "react-native";

import type { Reply } from "@/api/types";
import { AppText } from "@/components/AppText";
import { formatRelativeTime } from "@/features/stories/format";
import { radius, spacing, useTheme } from "@/theme";

import { ContentActions } from "./ContentActions";

export function ReplyCard({
  reply,
  disabled,
  onEdit,
  onDelete,
  hideBody = false,
  refresh,
}: {
  reply: Reply;
  disabled: boolean;
  onEdit?: () => void;
  onDelete?: () => void;
  hideBody?: boolean;
  refresh?: () => Promise<unknown>;
}) {
  const { colors } = useTheme();
  const name = reply.author.display_name ?? "Pulso member";
  const time = formatRelativeTime(reply.created_at);
  const edited = reply.edited_at !== null;
  return (
    <View
      testID={`reply-${reply.id}`}
      style={[styles.card, { borderColor: colors.borderSubtle, backgroundColor: colors.bgSurface }]}
    >
      {hideBody ? (
        <AppText>Your earlier reply · {time}</AppText>
      ) : (
        <View
          accessible
          accessibilityLabel={`${name}, ${time}${edited ? ", edited" : ""}: ${reply.body}`}
          style={styles.content}
        >
          <AppText variant="label">{name}</AppText>
          <AppText variant="caption" tone="secondary">
            {time}
            {edited ? " · Edited" : ""}
          </AppText>
          <AppText>{reply.body}</AppText>
        </View>
      )}
      <ContentActions
        kind="reply"
        disabled={disabled}
        onEdit={reply.viewer.is_author ? onEdit : undefined}
        onDelete={reply.viewer.is_author ? onDelete : undefined}
        report={
          !reply.viewer.is_author && !hideBody && refresh
            ? {
                target: {
                  kind: "reply",
                  id: reply.id,
                  opinionId: reply.opinion_id,
                  reported: reply.viewer.reported,
                },
                refresh,
              }
            : undefined
        }
      />
    </View>
  );
}

const styles = StyleSheet.create({
  card: { padding: spacing[16], borderRadius: radius.md, borderWidth: 1, gap: spacing[8] },
  content: { gap: spacing[4] },
});
