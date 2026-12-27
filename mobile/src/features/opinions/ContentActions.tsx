import { useState } from "react";
import { View } from "react-native";

import { AppText } from "@/components/AppText";
import { Button } from "@/components/Button";
import { useSession } from "@/session/SessionProvider";

import { ReportSheet, type ReportTarget } from "./ReportSheet";

type Props = {
  kind: "opinion" | "reply";
  onEdit?: () => void;
  onDelete?: () => void;
  report?: { target: ReportTarget; refresh: () => Promise<unknown> };
  disabled?: boolean;
};

function Menu({
  kind,
  onEdit,
  onDelete,
  report,
  disabled,
  accountId,
}: Props & { accountId: string }) {
  const [expanded, setExpanded] = useState(false);
  const [sheet, setSheet] = useState(false);
  const label = kind === "reply" ? "Reply" : "Opinion";
  function choose(action: () => void) {
    setExpanded(false);
    action();
  }
  return (
    <View>
      <Button
        label={`${label} options`}
        onPress={() => setExpanded((value) => !value)}
        variant="link"
        disabled={disabled}
      />
      {expanded ? (
        <>
          {onEdit ? (
            <Button
              label={`Edit ${kind === "reply" ? "reply" : "Opinion"}`}
              onPress={() => choose(onEdit)}
              variant="link"
              disabled={disabled}
            />
          ) : null}
          {onDelete ? (
            <Button
              label={`Delete ${kind === "reply" ? "reply" : "Opinion"}`}
              onPress={() => choose(onDelete)}
              variant="link"
              disabled={disabled}
            />
          ) : null}
          {report ? (
            <>
              {report.target.reported ? (
                <AppText tone="secondary">You reported this</AppText>
              ) : null}
              <Button
                label={report.target.reported ? "Change report reason" : "Report"}
                onPress={() => choose(() => setSheet(true))}
                variant="link"
                disabled={disabled}
              />
            </>
          ) : null}
        </>
      ) : null}
      {sheet && report ? (
        <ReportSheet
          accountId={accountId}
          target={report.target}
          refresh={report.refresh}
          close={() => setSheet(false)}
        />
      ) : null}
    </View>
  );
}

export function ContentActions(props: Props) {
  const { state, controller } = useSession();
  if (state.status !== "authenticated" || (!props.report && !props.onEdit && !props.onDelete))
    return null;
  return <Menu key={controller.sessionEpoch()} accountId={state.account.id} {...props} />;
}
