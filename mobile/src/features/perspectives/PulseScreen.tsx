import { Link, useRouter } from "expo-router";
import { RefreshControl, ScrollView, StyleSheet, View } from "react-native";

import { ApiError } from "@/api/errors";
import type {
  Participation,
  PerspectiveSummary,
  PositionValue,
  Pulse,
  PulseEntry,
  PulsePositionGroup,
} from "@/api/types";
import { AppText } from "@/components/AppText";
import { Button } from "@/components/Button";
import { Screen } from "@/components/Screen";
import { SectionHeading } from "@/components/SectionHeading";
import { ErrorState, LoadingState } from "@/components/StatusState";
import { OpinionCard } from "@/features/opinions/OpinionCard";
import { useStoryParticipation } from "@/features/opinions/useStoryOpinions";
import { InvalidStoryLink, StoryLoadError } from "@/features/stories/StoryScreens";
import {
  parseStoryId,
  perspectiveHref,
  storyOpinionComposeHref,
  storyOpinionsHref,
} from "@/navigation/routes";
import { useAccountId } from "@/session/SessionProvider";
import { MIN_TOUCH_TARGET, radius, spacing, useTheme } from "@/theme";

import { usePulse } from "./usePulse";

const EDGES = ["bottom", "left", "right"] as const;

export const PULSE_DISCLOSURE =
  "Opinions from Pulso users. These figures do not constitute a public opinion poll.";
export const SMALL_SAMPLE_NOTE = "Percentages appear once 10 people take part.";
export const NO_PERSPECTIVES =
  "No Perspectives yet. They appear when at least 3 Opinions make a similar point.";
export const UPDATING_PERSPECTIVES = "Updating Perspectives…";
export const SYSTEM_LABEL = "System label · not written by a person";
export const OWN_MEMBERSHIP = "Your Opinion is in this Perspective.";

/** Position names on the Pulse; the same words read in the list link. */
export const PULSE_POSITION_LABELS: Record<PositionValue, string> = {
  SUPPORT: "Support",
  OPPOSE: "Oppose",
  PARTIAL: "Partial",
  UNDECIDED: "Undecided",
};

/** A Perspective may have no label terms; it is then called just "Perspective". */
export function termsText(terms: readonly string[]): string {
  return terms.length ? terms.join(" · ") : "Perspective";
}

export function termsLabel(terms: readonly string[]): string {
  return terms.length ? `${terms.join(", ")}, system label` : "Perspective";
}

function plural(count: number, one: string, many: string): string {
  return `${count} ${count === 1 ? one : many}`;
}

/** One announcement for the whole distribution; counts only below the threshold. */
export function distributionSummary(pulse: Pulse): string {
  return pulse.distribution
    .map((entry) => {
      const name = PULSE_POSITION_LABELS[entry.position];
      return pulse.percentages_shown && entry.percent !== null
        ? `${name} ${entry.count}, ${entry.percent} percent`
        : `${name} ${entry.count}`;
    })
    .join("; ");
}

function Distribution({ pulse }: { pulse: Pulse }) {
  const { colors } = useTheme();
  const showPercent = (entry: PulseEntry) => pulse.percentages_shown && entry.percent !== null;
  return (
    <View style={styles.section}>
      <SectionHeading>Distribution</SectionHeading>
      <AppText testID="pulse-participants">
        {plural(pulse.participant_count, "participant", "participants")}
      </AppText>
      <View
        accessible
        accessibilityLabel={distributionSummary(pulse)}
        style={styles.rows}
        testID="pulse-distribution"
      >
        {pulse.distribution.map((entry) => (
          <View key={entry.position} style={styles.row}>
            <View style={styles.rowText}>
              <AppText variant="label" style={styles.rowLabel}>
                {PULSE_POSITION_LABELS[entry.position]}
              </AppText>
              <AppText>
                {entry.count}
                {showPercent(entry) ? ` · ${entry.percent}%` : ""}
              </AppText>
            </View>
            {showPercent(entry) ? (
              <View style={[styles.track, { backgroundColor: colors.borderSubtle }]}>
                <View
                  style={[
                    styles.bar,
                    { backgroundColor: colors.brandPrimary, width: `${entry.percent ?? 0}%` },
                  ]}
                />
              </View>
            ) : null}
          </View>
        ))}
      </View>
      {pulse.percentages_shown ? null : <AppText tone="secondary">{SMALL_SAMPLE_NOTE}</AppText>}
      <AppText tone="secondary" variant="caption">
        {PULSE_DISCLOSURE}
      </AppText>
    </View>
  );
}

function PerspectiveRow({ item, mine }: { item: PerspectiveSummary; mine: boolean }) {
  const { colors, typography } = useTheme();
  const terms = item.label_terms;
  return (
    <View
      style={[styles.card, { backgroundColor: colors.bgSurface, borderColor: colors.borderSubtle }]}
      testID={`perspective-${item.id}`}
    >
      <View accessible accessibilityLabel={termsLabel(terms)} style={styles.terms}>
        <AppText variant="label">{termsText(terms)}</AppText>
        <AppText tone="secondary" variant="caption">
          {SYSTEM_LABEL}
        </AppText>
      </View>
      <AppText>{plural(item.member_count, "Opinion", "Opinions")}</AppText>
      {item.representative ? <OpinionCard opinion={item.representative} variant="quote" /> : null}
      {item.has_counterpoint ? <AppText tone="secondary">Has a counterpoint</AppText> : null}
      {mine ? <AppText variant="label">{OWN_MEMBERSHIP}</AppText> : null}
      <Link
        href={perspectiveHref(item.id)}
        accessibilityRole="link"
        accessibilityLabel={
          terms.length ? `Open Perspective: ${terms.join(", ")}` : "Open Perspective"
        }
        style={[styles.link, typography.label, { color: colors.brandPrimary }]}
      >
        Open Perspective
      </Link>
    </View>
  );
}

function PositionPerspectives({
  storyId,
  group,
  viewerPerspective,
}: {
  storyId: string;
  group: PulsePositionGroup;
  viewerPerspective: string | null;
}) {
  const { colors, typography } = useTheme();
  const name = PULSE_POSITION_LABELS[group.position];
  if (group.items.length === 0 && group.unassigned_count === 0) return null;
  return (
    <View style={styles.section} testID={`pulse-position-${group.position}`}>
      <AppText accessibilityRole="header" variant="label">
        {name}
      </AppText>
      {group.items.map((item) => (
        <PerspectiveRow key={item.id} item={item} mine={item.id === viewerPerspective} />
      ))}
      {group.more_count > 0 ? <AppText tone="secondary">+{group.more_count} more</AppText> : null}
      {group.unassigned_count > 0 ? (
        <View style={styles.unassigned}>
          <AppText>
            {plural(group.unassigned_count, "Opinion", "Opinions")} not in a Perspective ·{" "}
          </AppText>
          <Link
            href={storyOpinionsHref(storyId, group.position)}
            accessibilityRole="link"
            style={[styles.link, typography.label, { color: colors.brandPrimary }]}
          >
            {`See all ${name} Opinions`}
          </Link>
        </View>
      ) : null}
    </View>
  );
}

function Perspectives({ pulse }: { pulse: Pulse }) {
  const { colors } = useTheme();
  const { state, by_position } = pulse.perspectives;
  const none = by_position.every((group) => group.items.length === 0);
  return (
    <View style={styles.section}>
      <SectionHeading>Perspectives</SectionHeading>
      {state === "UPDATING" ? (
        <View
          accessibilityLiveRegion="polite"
          style={[styles.banner, { borderColor: colors.borderSubtle }]}
        >
          <AppText>{UPDATING_PERSPECTIVES}</AppText>
        </View>
      ) : null}
      {none ? <AppText tone="secondary">{NO_PERSPECTIVES}</AppText> : null}
      {by_position.map((group) => (
        <PositionPerspectives
          key={group.position}
          storyId={pulse.story_id}
          group={group}
          viewerPerspective={pulse.viewer.perspective_id}
        />
      ))}
    </View>
  );
}

/** The Phase 4 composer entrance: the label follows the viewer's private participation. */
function ComposerAction({ storyId, value }: { storyId: string; value?: Participation }) {
  const router = useRouter();
  if (!value?.story_available) return null;
  const published = value.opinion?.state === "PUBLISHED";
  if (!published && !value.can_publish && value.blocked_reason !== "display_name_required")
    return null;
  return (
    <Button
      label={published ? "Edit my Opinion" : "Give my Opinion"}
      onPress={() => router.push(storyOpinionComposeHref(storyId))}
    />
  );
}

function isGone(error: unknown): boolean {
  return error instanceof ApiError && (error.status === 404 || error.status === 410);
}

function PulseContent({ accountId, storyId }: { accountId: string; storyId: string }) {
  const { colors } = useTheme();
  const { query, refreshing, refresh } = usePulse(accountId, storyId);
  const participation = useStoryParticipation(accountId, storyId);
  if (isGone(query.error))
    return (
      <Screen edges={[...EDGES]}>
        <StoryLoadError error={query.error} onRetry={() => void refresh()} />
      </Screen>
    );
  if (query.data === undefined)
    return (
      <Screen edges={[...EDGES]}>
        {query.isError ? (
          <ErrorState
            title="The Pulse is unavailable right now"
            message="Could not load the Pulse. Check your connection and try again."
            primary={{ label: "Try again", onPress: () => void refresh() }}
          />
        ) : (
          <LoadingState label="Loading the Pulse" />
        )}
      </Screen>
    );
  const pulse = query.data;
  return (
    <Screen edges={[...EDGES]} scroll={false}>
      <ScrollView
        testID="pulse-scroll"
        contentContainerStyle={styles.content}
        style={[styles.fill, { backgroundColor: colors.bgCanvas }]}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => void refresh()} />}
      >
        <AppText variant="screenTitle">The Pulse</AppText>
        {query.isRefetchError ? (
          <ErrorState
            message="Could not refresh the Pulse. The earlier figures are still shown."
            primary={{ label: "Try refreshing again", onPress: () => void refresh() }}
          />
        ) : null}
        <Distribution pulse={pulse} />
        <Perspectives pulse={pulse} />
        <ComposerAction storyId={storyId} value={participation.data} />
      </ScrollView>
    </Screen>
  );
}

/** The Pulse of one Story: position distribution and Perspectives by position (#93). */
export function PulseScreen({ storyIdParam }: { storyIdParam: unknown }) {
  const accountId = useAccountId();
  const storyId = parseStoryId(storyIdParam);
  if (storyId === null) return <InvalidStoryLink />;
  if (accountId === null) return null;
  return <PulseContent key={`${accountId}:${storyId}`} accountId={accountId} storyId={storyId} />;
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  content: { flexGrow: 1, gap: spacing[16], padding: spacing[16] },
  section: { gap: spacing[8] },
  rows: { gap: spacing[8] },
  row: { gap: spacing[4] },
  rowText: {
    flexDirection: "row",
    flexWrap: "wrap",
    justifyContent: "space-between",
    gap: spacing[8],
  },
  rowLabel: { flexShrink: 1 },
  track: { height: 8, borderRadius: radius.sm, overflow: "hidden" },
  bar: { height: 8 },
  card: { padding: spacing[16], borderWidth: 1, borderRadius: radius.md, gap: spacing[8] },
  terms: { gap: spacing[4] },
  banner: { padding: spacing[8], borderWidth: 1, borderRadius: radius.md },
  unassigned: { flexDirection: "row", flexWrap: "wrap", alignItems: "center" },
  link: {
    minHeight: MIN_TOUCH_TARGET,
    paddingVertical: spacing[8],
    textDecorationLine: "underline",
  },
});
