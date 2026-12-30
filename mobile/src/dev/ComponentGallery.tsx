import { useState, type ReactNode } from "react";
import { ScrollView, StyleSheet, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { POSITION_VALUES, type PositionValue } from "@/api/types";
import { AppText } from "@/components/AppText";
import { Button } from "@/components/Button";
import { Card } from "@/components/Card";
import { Chip, ChipGroup } from "@/components/Chip";
import { Notice } from "@/components/Notice";
import { Option, OptionGroup } from "@/components/Option";
import { PositionTag } from "@/components/Position";
import { LinkRow, MenuRow } from "@/components/Row";
import { SectionHeading } from "@/components/SectionHeading";
import { SkeletonCard } from "@/components/Skeleton";
import { SourceRow } from "@/components/SourceRow";
import {
  EmptyState,
  ErrorNotice,
  ErrorState,
  LoadingState,
  StatusLabel,
} from "@/components/StatusState";
import { SystemTag } from "@/components/SystemTag";
import { TextField } from "@/components/TextField";
import { SchemeOverride, spacing, useTheme, type ColorScheme } from "@/theme";

const noop = () => undefined;
const TRY_AGAIN = { label: "Try again", onPress: noop };

function Part({ title, children }: { title: string; children: ReactNode }) {
  return (
    <View style={styles.part}>
      <SectionHeading>{title}</SectionHeading>
      {children}
    </View>
  );
}

function Buttons() {
  return (
    <Part title="Button">
      <Button label="Primary" onPress={noop} />
      <Button icon="pen-line" label="With icon, stretched" onPress={noop} stretch />
      <Button label="Secondary" onPress={noop} variant="secondary" />
      <Button icon="trash-2" label="Confirm deletion" onPress={noop} variant="danger" />
      <Button label="Link" onPress={noop} variant="link" />
      <Button disabled label="Disabled" onPress={noop} />
      <Button busy label="Signing in…" onPress={noop} />
    </Part>
  );
}

function Fields() {
  const [name, setName] = useState("");
  const [argument, setArgument] = useState("Raise it, but keep the student price.");
  return (
    <Part title="Text field">
      <TextField
        helper="Shown beside your Opinions and replies."
        label="Display name"
        onChangeText={setName}
        value={name}
      />
      <TextField
        autoComplete="current-password"
        error="The username or password is incorrect."
        label="Password"
        secureTextEntry
        textContentType="password"
      />
      <TextField
        counter={{ count: argument.length, max: 500 }}
        label="Your argument"
        multiline
        onChangeText={setArgument}
        value={argument}
      />
      <TextField editable={false} label="Disabled" value="rafa.lima" />
    </Part>
  );
}

function Choices() {
  const [position, setPosition] = useState<PositionValue | null>("PARTIAL");
  const [filter, setFilter] = useState<PositionValue | null>(null);
  const [reason, setReason] = useState("Harassment");
  const [areas, setAreas] = useState<readonly string[]>(["Science"]);
  return (
    <>
      <Part title="Options">
        <OptionGroup choice="one" label="Your position">
          {POSITION_VALUES.map((value) => (
            <Option
              choice="one"
              key={value}
              onPress={() => setPosition(value)}
              position={value}
              selected={position === value}
            />
          ))}
        </OptionGroup>
        <OptionGroup choice="one" error="Choose a reason." label="Report reason">
          {["Spam", "Harassment"].map((label) => (
            <Option
              choice="one"
              key={label}
              label={label}
              onPress={() => setReason(label)}
              selected={reason === label}
            />
          ))}
        </OptionGroup>
        <OptionGroup choice="many" label="Areas">
          {["Science", "Culture"].map((label) => (
            <Option
              choice="many"
              key={label}
              label={label}
              onPress={() =>
                setAreas((now) =>
                  now.includes(label) ? now.filter((area) => area !== label) : [...now, label],
                )
              }
              selected={areas.includes(label)}
            />
          ))}
          <Option choice="many" disabled label="Disabled" onPress={noop} selected />
        </OptionGroup>
      </Part>
      <Part title="Chips">
        <ChipGroup label="Filter Opinions by position">
          <Chip label="All" onPress={() => setFilter(null)} selected={filter === null} />
          {POSITION_VALUES.map((value) => (
            <Chip
              key={value}
              onPress={() => setFilter(value)}
              position={value}
              selected={filter === value}
            />
          ))}
        </ChipGroup>
      </Part>
    </>
  );
}

function Content() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Part title="Card, positions and system tag">
        <Card>
          <View style={styles.wrap}>
            {POSITION_VALUES.map((value) => (
              <PositionTag key={value} position={value} />
            ))}
          </View>
          <AppText variant="label">Fleet renewal · Air conditioning · Fewer breakdowns</AppText>
          <SystemTag />
          <LinkRow label="Open this Perspective" onPress={noop} />
          <LinkRow
            expanded={open}
            label="Cited publications"
            onPress={() => setOpen((value) => !value)}
          />
          {open ? <SourceRow publisher="Harbor Times" title="Storm closes port" /> : null}
        </Card>
      </Part>
      <Part title="Notices">
        <Notice icon="tag" message="No Perspectives yet." />
        <Notice icon="info" message="Your session has ended. Sign in again." tone="quiet" />
        <Notice
          icon="check"
          message="Your position counts once in the Pulse."
          title="Your Opinion is published."
          tone="brand"
        />
        <Notice icon="triangle-alert" message="Not published." tone="danger" />
        <ErrorNotice
          message="Could not refresh Opinions. The earlier list is still shown."
          primary={{ label: "Try refreshing again", onPress: noop }}
        />
      </Part>
      <Part title="Menu">
        <View>
          <MenuRow
            detail="On · 3 areas"
            icon="sliders-horizontal"
            label="Personalization"
            onPress={noop}
          />
          <MenuRow icon="log-out" label="Sign out" last onPress={noop} tone="danger" />
        </View>
      </Part>
      <Part title="Status">
        <View style={styles.wrap}>
          <StatusLabel label="Updating" />
          <StatusLabel label="Unavailable" tone="attention" />
        </View>
      </Part>
    </>
  );
}

function States() {
  return (
    <>
      <Part title="Loading">
        <LoadingState label="Loading Opinions">
          <SkeletonCard />
        </LoadingState>
        <LoadingState label="Restoring your session" />
      </Part>
      <Part title="Full-screen states">
        <ErrorState
          message="Could not load Opinions. Check your connection and try again."
          primary={TRY_AGAIN}
          secondary={{ label: "Go to Feed", onPress: noop }}
          title="Opinions unavailable right now"
        />
        <EmptyState
          icon="message-circle"
          message="Try another position filter."
          title="No Opinions yet"
        />
      </Part>
    </>
  );
}

function Theme() {
  const { colors, scheme } = useTheme();
  return (
    <View style={[styles.theme, { backgroundColor: colors.bgCanvas }]} testID={`gallery-${scheme}`}>
      <AppText variant="screenTitle">{scheme === "light" ? "Light" : "Dark"}</AppText>
      <Buttons />
      <Fields />
      <Choices />
      <Content />
      <States />
    </View>
  );
}

const SCHEMES: readonly ColorScheme[] = ["light", "dark"];

/** Every shared component and state, in both themes. Development only: see mobile/README.md. */
export function ComponentGallery() {
  const { colors } = useTheme();
  return (
    <SafeAreaView style={[styles.fill, { backgroundColor: colors.bgCanvas }]}>
      <ScrollView contentContainerStyle={styles.themes} keyboardShouldPersistTaps="handled">
        {SCHEMES.map((scheme) => (
          <SchemeOverride.Provider key={scheme} value={scheme}>
            <Theme />
          </SchemeOverride.Provider>
        ))}
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  themes: { flexDirection: "row", flexWrap: "wrap" },
  theme: { flexGrow: 1, flexBasis: 340, gap: spacing[32], padding: spacing[16] },
  part: { gap: spacing[12] },
  wrap: { flexDirection: "row", flexWrap: "wrap", gap: spacing[8] },
});
