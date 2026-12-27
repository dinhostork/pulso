import { useState } from "react";
import { StyleSheet, View } from "react-native";

import { AppText } from "@/components/AppText";
import { Button } from "@/components/Button";
import { SectionHeading } from "@/components/SectionHeading";
import { openPublisherUrl } from "@/navigation/external";
import { spacing } from "@/theme";

import { DATA_LICENCE_LINKS, DATA_LICENCES_TEXT, LINK_FAILED_TEXT } from "./copy";

/** Where the ranking weights come from, with links to the dataset and its licences. */
export function DataLicences() {
  const [failed, setFailed] = useState(false);
  return (
    <View style={styles.section}>
      <SectionHeading>Data licences</SectionHeading>
      <AppText tone="secondary">{DATA_LICENCES_TEXT}</AppText>
      {failed ? <AppText accessibilityLiveRegion="polite">{LINK_FAILED_TEXT}</AppText> : null}
      {DATA_LICENCE_LINKS.map(({ label, url }) => (
        <Button
          key={url}
          label={label}
          hint="Opens outside Pulso"
          onPress={() => {
            setFailed(false);
            void openPublisherUrl(url).then((result) => setFailed(result !== "opened"));
          }}
          variant="link"
        />
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  section: { gap: spacing[8] },
});
