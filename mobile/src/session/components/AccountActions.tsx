import { useRouter } from "expo-router";
import { StyleSheet, View } from "react-native";

import { AppText } from "@/components/AppText";
import { Button } from "@/components/Button";
import { LICENCES_HREF } from "@/navigation/routes";
import { spacing } from "@/theme";

import { useSession } from "../SessionProvider";

/** The signed-in account, the licences and the always-reachable sign-out action for tab headers. */
export function AccountActions() {
  const router = useRouter();
  const { state, controller } = useSession();
  return (
    <View style={styles.container}>
      {state.status === "authenticated" ? (
        <AppText tone="secondary" variant="caption">
          Signed in as {state.account.username}
        </AppText>
      ) : null}
      <Button
        hint="Fonts and icons used in Pulso"
        label="Licences"
        onPress={() => router.push(LICENCES_HREF)}
        variant="link"
      />
      <Button label="Sign out" onPress={() => void controller.logout()} variant="secondary" />
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: spacing[8] },
});
