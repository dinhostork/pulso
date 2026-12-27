import { StyleSheet, View } from "react-native";

import { AppText } from "@/components/AppText";
import { spacing } from "@/theme";

import { NOTICE_INTRO, NOTICE_SECTIONS } from "./copy";

/** The notice, word for word: the text a reader acknowledges and can read again later. */
export function NoticeText() {
  return (
    <View style={styles.notice}>
      <AppText>{NOTICE_INTRO}</AppText>
      {NOTICE_SECTIONS.map(({ title, items, text }) => (
        <View key={title} style={styles.section}>
          <AppText accessibilityRole="header" variant="label">
            {title}
          </AppText>
          {items?.map((item) => (
            <AppText key={item} accessibilityLabel={item}>
              {`•  ${item}`}
            </AppText>
          ))}
          {text ? <AppText>{text}</AppText> : null}
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  notice: { gap: spacing[16] },
  section: { gap: spacing[4] },
});
