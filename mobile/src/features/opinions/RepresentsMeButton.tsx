import { useState } from "react";
import { Pressable, StyleSheet, View } from "react-native";

import type { PublishedOpinion } from "@/api/types";
import { AppText } from "@/components/AppText";
import { Button } from "@/components/Button";
import { Icon } from "@/components/Icon";
import { MIN_TOUCH_TARGET, radius, spacing, useTheme } from "@/theme";

import { useRepresentsMe } from "./useRepresentsMe";

export const REPRESENT_HINT =
  "Marks that this argument represents your view. It is not a vote and does not change your position.";

function failureCopy(reason: string) {
  switch (reason) {
    case "rate_limited":
      return "Too many requests. Wait before trying again.";
    case "unavailable":
      return "This Story is no longer available.";
    case "not_found":
    case "conflict:opinion_not_open":
      return "This Opinion is no longer open to marks.";
    case "unconfirmed":
      return "Pulso could not confirm your mark. Check your connection and try again.";
    default:
      return "Your mark was not changed. Try again.";
  }
}

export function RepresentsMeButton({
  accountId,
  opinion,
  refresh,
}: {
  accountId: string;
  opinion: PublishedOpinion;
  refresh: () => Promise<unknown>;
}) {
  const { colors } = useTheme();
  const [keptRevision, setKeptRevision] = useState<number | null>(null);
  const [focused, setFocused] = useState(false);
  const { pending, failure, write } = useRepresentsMe(accountId, opinion, refresh);
  const own = opinion.viewer.is_author;
  const selected = opinion.viewer.represents_me;
  const unavailable =
    failure?.reason === "unavailable" ||
    failure?.reason === "not_found" ||
    failure?.reason === "conflict:opinion_not_open";
  const disabled = own || pending || unavailable;
  const outdated =
    selected && opinion.viewer.represents_me_outdated && keptRevision !== opinion.revision;
  return (
    <View style={styles.group}>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel="Represents me"
        accessibilityHint={REPRESENT_HINT}
        accessibilityState={{ selected, disabled, busy: pending }}
        disabled={disabled}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        onPress={() => {
          setKeptRevision(null);
          void write(selected ? "unmark" : "mark");
        }}
        style={[
          styles.button,
          { borderColor: focused || selected ? colors.brandPrimary : colors.borderStrong },
        ]}
      >
        {selected ? <Icon color="brandPrimary" name="check" /> : null}
        <AppText style={styles.buttonText} variant="label">
          Represents me
        </AppText>
      </Pressable>
      {own ? (
        <AppText variant="caption" tone="secondary">
          Your own Opinion
        </AppText>
      ) : null}
      {outdated ? (
        <View style={styles.group}>
          <AppText tone="secondary">Edited after you marked it</AppText>
          <Button
            label="Keep"
            variant="secondary"
            onPress={() => setKeptRevision(opinion.revision)}
            disabled={pending}
          />
          <Button
            label="Mark again"
            variant="secondary"
            onPress={() => void write("remark")}
            busy={pending}
            disabled={unavailable}
          />
        </View>
      ) : null}
      {failure ? (
        <>
          <AppText accessibilityRole="alert" accessibilityLiveRegion="assertive">
            {failureCopy(failure.reason)}
          </AppText>
          <Button
            label={unavailable ? "Refresh Opinion" : "Try again"}
            onPress={() => void (unavailable ? refresh() : write(failure.intent))}
            busy={pending}
            variant="secondary"
          />
        </>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  group: { gap: spacing[4] },
  button: {
    alignSelf: "flex-start",
    minHeight: MIN_TOUCH_TARGET,
    flexDirection: "row",
    alignItems: "center",
    gap: spacing[4],
    paddingHorizontal: spacing[8],
    borderWidth: 2,
    borderRadius: radius.md,
  },
  buttonText: { flexShrink: 1 },
});
