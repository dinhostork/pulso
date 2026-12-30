import type { ReactNode } from "react";
import { ActivityIndicator, StyleSheet, View } from "react-native";

import { radius, spacing, useTheme } from "@/theme";

import { AppText } from "./AppText";
import { Button } from "./Button";
import { Icon, type IconName } from "./Icon";
import { Notice } from "./Notice";

export interface StateAction {
  label: string;
  onPress: () => void;
  hint?: string;
}

function Actions({ primary, secondary }: { primary?: StateAction; secondary?: StateAction }) {
  if (!primary && !secondary) return null;
  return (
    <View style={styles.actions}>
      {primary ? <Button {...primary} stretch /> : null}
      {secondary ? <Button {...secondary} stretch variant="secondary" /> : null}
    </View>
  );
}

/**
 * Progress with a visible and announced label; never an unlabeled spinner.
 * `children` are the skeletons of what is loading, hidden from screen readers.
 */
export function LoadingState({ label, children }: { label: string; children?: ReactNode }) {
  const { colors } = useTheme();
  return (
    <View style={children ? styles.skeletons : styles.container}>
      <View accessibilityLiveRegion="polite" style={styles.progress}>
        <ActivityIndicator accessibilityLabel={label} color={colors.brandPrimary} />
        <AppText style={styles.shrink} tone="secondary" variant="smallLabel">
          {label}
        </AppText>
      </View>
      {children ? (
        <View aria-hidden style={styles.skeletons}>
          {children}
        </View>
      ) : null}
    </View>
  );
}

/** The icon in its circle. It repeats the words below it, so it stays silent. */
function StateIcon({ name }: { name: IconName }) {
  const { colors } = useTheme();
  return (
    <View style={[styles.circle, { backgroundColor: colors.bgSunken }]}>
      <Icon color="textSecondary" name={name} size="xl" />
    </View>
  );
}

/**
 * A failure that leaves nothing to show, explained in words and announced as an
 * alert, with a way forward. `primary` is usually retry; `secondary` leaves the
 * failing screen. When the content stays on screen, use `ErrorNotice`.
 */
export function ErrorState({
  title,
  message,
  icon = "cloud-off",
  primary,
  secondary,
}: {
  title?: string;
  message: string;
  /** The default says that loading failed; use `info` when trying again cannot help. */
  icon?: IconName;
  primary?: StateAction;
  secondary?: StateAction;
}) {
  return (
    <View style={styles.container}>
      <StateIcon name={icon} />
      {title ? (
        <AppText style={styles.centered} variant="screenTitle">
          {title}
        </AppText>
      ) : null}
      <AppText
        accessibilityLiveRegion="assertive"
        accessibilityRole="alert"
        style={styles.centered}
        tone="secondary"
        variant="bodyLarge"
      >
        {message}
      </AppText>
      <Actions primary={primary} secondary={secondary} />
    </View>
  );
}

/** A failure beside content that is still shown, such as a refresh or the next page. */
export function ErrorNotice({ message, primary }: { message: string; primary: StateAction }) {
  return (
    <Notice announce="alert" icon="cloud-off" message={message}>
      <Button {...primary} variant="secondary" />
    </Notice>
  );
}

/** A successful response with nothing to show; distinct from an error. */
export function EmptyState({
  title,
  message,
  icon,
  action,
}: {
  title: string;
  message?: string;
  icon: IconName;
  action?: StateAction;
}) {
  return (
    <View style={styles.container}>
      <StateIcon name={icon} />
      <AppText style={styles.centered} variant="screenTitle">
        {title}
      </AppText>
      {message ? (
        <AppText style={styles.centered} tone="secondary" variant="bodyLarge">
          {message}
        </AppText>
      ) : null}
      <Actions primary={action} />
    </View>
  );
}

export type StatusTone = "neutral" | "attention";

/**
 * A short text status such as "Updating" or "Unavailable". The words carry the
 * meaning; the outline only groups them, so status never depends on color.
 */
export function StatusLabel({ label, tone = "neutral" }: { label: string; tone?: StatusTone }) {
  const { colors } = useTheme();
  return (
    <View
      accessibilityLabel={`Status: ${label}`}
      accessible
      style={[
        styles.status,
        { borderColor: tone === "attention" ? colors.statusDanger : colors.borderStrong },
      ]}
    >
      <AppText tone={tone === "attention" ? "danger" : "secondary"} variant="caption">
        {label}
      </AppText>
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flexGrow: 1,
    alignItems: "center",
    justifyContent: "center",
    gap: spacing[12],
    paddingVertical: spacing[24],
  },
  circle: {
    width: 72,
    height: 72,
    alignItems: "center",
    justifyContent: "center",
    borderRadius: 36,
  },
  centered: { textAlign: "center" },
  shrink: { flexShrink: 1 },
  progress: {
    minHeight: 32,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: spacing[8],
  },
  skeletons: { gap: spacing[16] },
  actions: { alignSelf: "stretch", gap: spacing[8], marginTop: spacing[8] },
  status: {
    alignSelf: "flex-start",
    borderRadius: radius.sm,
    borderWidth: 1,
    paddingHorizontal: spacing[8],
    paddingVertical: 2,
  },
});
