// Test-only wire examples, imported from the docs so they cannot drift: never runtime data.
import errors from "../../../docs/contracts/opinion-engine/errors.json";
import perspectiveMembers from "../../../docs/contracts/opinion-engine/perspective-members.json";
import perspectiveOther from "../../../docs/contracts/opinion-engine/perspective-viewer-b.json";
import perspective from "../../../docs/contracts/opinion-engine/perspective.json";
import pulseEmpty from "../../../docs/contracts/opinion-engine/pulse-empty.json";
import pulseSmall from "../../../docs/contracts/opinion-engine/pulse-small.json";
import pulseUpdating from "../../../docs/contracts/opinion-engine/pulse-updating.json";
import pulseOther from "../../../docs/contracts/opinion-engine/pulse-viewer-b.json";
import pulse from "../../../docs/contracts/opinion-engine/pulse.json";

export const opinionEngineFixtures = {
  errors,
  perspective,
  perspectiveMembers,
  perspectiveOther,
  pulse,
  pulseEmpty,
  pulseOther,
  pulseSmall,
  pulseUpdating,
};
