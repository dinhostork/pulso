import { useState, type Ref } from "react";
import { StyleSheet, TextInput, View, type TextInputProps } from "react-native";

import { radius, spacing, useTheme } from "@/theme";

import { AppText } from "./AppText";
import { useFocusRing } from "./Control";
import { FieldError } from "./FieldError";

export interface TextFieldProps extends Omit<TextInputProps, "style" | "accessibilityLabel"> {
  /** Always visible above the field, and its name for screen readers. */
  label: string;
  helper?: string;
  error?: string | null;
  /** Shown as "68 / 500". The caller counts, because the server's rule is not `length`. */
  counter?: { count: number; max: number };
  ref?: Ref<TextInput>;
}

/**
 * A field with its label, help, error and counter. Every other prop goes to the
 * input, so a password keeps its autofill, paste and secure entry.
 */
export function TextField({
  label,
  helper,
  error,
  counter,
  editable = true,
  multiline = false,
  onBlur,
  onFocus,
  accessibilityHint,
  ref,
  ...props
}: TextFieldProps) {
  const { colors, typography } = useTheme();
  const [focused, setFocused] = useState(false);
  const ring = useFocusRing(focused);
  const over = counter !== undefined && counter.count > counter.max;
  const hint = [error, helper, accessibilityHint].filter(Boolean).join(" ");
  return (
    <View style={styles.field}>
      {/* The input has this name already; reading it twice would only slow people down. */}
      <AppText aria-hidden variant="label">
        {label}
      </AppText>
      <View
        style={[
          styles.box,
          { backgroundColor: colors.bgSurface, borderColor: colors.borderStrong },
          error ? { borderColor: colors.statusDanger, borderWidth: 2, margin: -0.5 } : null,
          editable ? null : styles.inactive,
          ring,
        ]}
        testID="field-box"
      >
        <TextInput
          {...props}
          accessibilityHint={hint || undefined}
          accessibilityLabel={label}
          accessibilityState={{ disabled: !editable }}
          editable={editable}
          multiline={multiline}
          onBlur={(event) => {
            setFocused(false);
            onBlur?.(event);
          }}
          onFocus={(event) => {
            setFocused(true);
            onFocus?.(event);
          }}
          placeholderTextColor={colors.textTertiary}
          ref={ref}
          style={[
            typography.bodyLarge,
            styles.input,
            multiline && styles.area,
            { color: colors.textPrimary },
          ]}
        />
      </View>
      {helper ? (
        <AppText aria-hidden tone="secondary" variant="caption">
          {helper}
        </AppText>
      ) : null}
      {error || counter ? (
        <View style={styles.foot}>
          <View style={styles.error}>{error ? <FieldError>{error}</FieldError> : null}</View>
          {counter ? (
            <AppText
              accessibilityLabel={`${counter.count} of ${counter.max} characters`}
              tone={over ? "danger" : "secondary"}
              variant="caption"
            >
              {counter.count} / {counter.max}
            </AppText>
          ) : null}
        </View>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  field: { gap: 6 },
  box: { borderWidth: 1.5, borderRadius: radius.md },
  inactive: { opacity: 0.5 },
  input: {
    minHeight: 48,
    paddingHorizontal: spacing[12],
    paddingVertical: spacing[12],
    // The browser's own outline would repeat the ring of the box.
    outlineWidth: 0,
  },
  area: { minHeight: 132, textAlignVertical: "top" },
  foot: { flexDirection: "row", gap: spacing[8] },
  error: { flex: 1 },
});
