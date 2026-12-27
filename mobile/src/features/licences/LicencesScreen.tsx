import { StyleSheet, View } from "react-native";

import { AppText } from "@/components/AppText";
import { Screen } from "@/components/Screen";
import { spacing } from "@/theme";

import { LICENSED_WORKS, type LicensedWork } from "./works";

/**
 * Licence files break their lines near 80 columns, which would leave ragged
 * short lines on a phone. A line that fills the column continues in the next
 * one; short lines, such as headings, stay as they are. Rules made of dashes are
 * left out. No word changes.
 */
export function paragraphs(text: string): string[] {
  return text
    .split(/\n\s*\n/)
    .map((block) =>
      block
        .trim()
        .split("\n")
        .map((line) => line.trim())
        .filter((line) => !/^-+$/.test(line))
        .reduce(
          (joined, line, index, lines) =>
            index === 0 ? line : `${joined}${lines[index - 1].length >= 55 ? " " : "\n"}${line}`,
          "",
        ),
    )
    .filter((block) => block !== "");
}

function Work({ work }: { work: LicensedWork }) {
  return (
    <View style={styles.work} testID={`licence-${work.name}`}>
      <AppText variant="screenTitle">{work.name}</AppText>
      <AppText>{work.use}</AppText>
      <AppText variant="label">{work.licence}</AppText>
      {paragraphs(work.text).map((paragraph, index) => (
        <AppText key={index} tone="secondary" variant="caption">
          {paragraph}
        </AppText>
      ))}
    </View>
  );
}

/** Notices and licence texts of the fonts and icons. All of it ships in the app. */
export function LicencesScreen() {
  return (
    <Screen edges={["bottom", "left", "right"]}>
      <AppText>Fonts and icons used in Pulso</AppText>
      {LICENSED_WORKS.map((work) => (
        <Work key={work.name} work={work} />
      ))}
    </Screen>
  );
}

const styles = StyleSheet.create({
  work: { gap: spacing[8], paddingTop: spacing[16] },
});
