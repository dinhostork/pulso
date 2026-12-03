import { StyleSheet, View } from "react-native";

import type { Reply } from "@/api/types";
import { AppText } from "@/components/AppText";
import { Button } from "@/components/Button";
import { formatRelativeTime } from "@/features/stories/format";
import { radius, spacing, useTheme } from "@/theme";

export function ReplyCard({
  reply,
  disabled,
  onEdit,
  onDelete,
  hideBody = false,
}: {
  reply: Reply;
  disabled: boolean;
  onEdit?: () => void;
  onDelete?: () => void;
  hideBody?: boolean;
}) {
  const { colors } = useTheme();
  const name = reply.author.display_name ?? "Pulso member";
  const time = formatRelativeTime(reply.created_at);
  const edited = reply.edited_at !== null;
  return (
    <View
      testID={`reply-${reply.id}`}
      style={[styles.card, { borderColor: colors.border, backgroundColor: colors.surface }]}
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
          <AppText variant="caption" tone="muted">
            {time}
            {edited ? " · Edited" : ""}
          </AppText>
          <AppText>{reply.body}</AppText>
        </View>
      )}
      {reply.viewer.is_author && (
        <View style={styles.actions}>
          {onEdit ? (
            <Button label="Edit reply" variant="link" onPress={onEdit} disabled={disabled} />
          ) : null}
          {onDelete ? (
            <Button label="Delete reply" variant="link" onPress={onDelete} disabled={disabled} />
          ) : null}
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  card: { padding: spacing.md, borderRadius: radius.md, borderWidth: 1, gap: spacing.sm },
  content: { gap: spacing.xs },
  actions: { flexDirection: "row", flexWrap: "wrap" },
});
