import { View } from "react-native";
import Svg, { Circle, Path, Rect } from "react-native-svg";

import { useTheme, type Palette } from "@/theme";

import { LUCIDE_ICONS, type IconName, type IconShape } from "../../assets/icons/lucide/icons";

export type { IconName };

const SIZE = { sm: 16, md: 20, lg: 24, xl: 30 } as const;

function Shape({ shape }: { shape: IconShape }) {
  switch (shape[0]) {
    case "path":
      return <Path {...shape[1]} />;
    case "circle":
      return <Circle {...shape[1]} />;
    case "rect":
      return <Rect {...shape[1]} />;
  }
}

/**
 * A Lucide icon. It is decorative, and hidden from screen readers, unless
 * `label` says what it means. An icon inside a control needs no label: the
 * control has the name.
 */
export function Icon({
  name,
  size = "md",
  color = "textPrimary",
  label,
}: {
  name: IconName;
  size?: keyof typeof SIZE;
  color?: keyof Palette;
  label?: string;
}) {
  const { colors } = useTheme();
  const access = label
    ? ({ accessible: true, accessibilityLabel: label, accessibilityRole: "image" } as const)
    : ({ "aria-hidden": true } as const);
  return (
    <View {...access} testID={`icon-${name}`}>
      <Svg
        color={colors[color]}
        fill="none"
        height={SIZE[size]}
        stroke="currentColor"
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeWidth={2}
        viewBox="0 0 24 24"
        width={SIZE[size]}
      >
        {LUCIDE_ICONS[name].map((shape, index) => (
          <Shape key={index} shape={shape} />
        ))}
      </Svg>
    </View>
  );
}
