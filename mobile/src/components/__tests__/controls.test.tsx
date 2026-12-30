import { fireEvent, render, screen } from "@testing-library/react-native";
import { AccessibilityInfo, Platform, StyleSheet } from "react-native";

import { POSITION_VALUES } from "@/api/types";
import { Chip, ChipGroup } from "@/components/Chip";
import { Notice } from "@/components/Notice";
import { Option, OptionGroup } from "@/components/Option";
import { PositionTag } from "@/components/Position";
import { POSITIONS } from "@/components/positions";
import { LinkRow, MenuRow } from "@/components/Row";
import { SystemTag } from "@/components/SystemTag";
import { TextField } from "@/components/TextField";
import { MIN_TOUCH_TARGET, palettes } from "@/theme";

const HIDDEN = { includeHiddenElements: true };
const colors = palettes.light;

function flat(element: { props: { style?: unknown } }): Record<string, unknown> {
  return (StyleSheet.flatten(element.props.style as never) ?? {}) as Record<string, unknown>;
}

afterEach(() => {
  jest.restoreAllMocks();
  jest.clearAllMocks();
});

describe("TextField", () => {
  it("keeps its label on screen while typing, and names the input once", async () => {
    const onChangeText = jest.fn();
    await render(<TextField label="Username" onChangeText={onChangeText} value="rafa" />);
    expect(screen.getAllByLabelText("Username")).toHaveLength(1);
    expect(screen.getByText("Username", HIDDEN)).toBeTruthy();
    await fireEvent.changeText(screen.getByLabelText("Username"), "rafa.lima");
    expect(onChangeText).toHaveBeenCalledWith("rafa.lima");
  });

  it("puts the error below the field, announces it and repeats it on focus", async () => {
    const announce = jest
      .spyOn(AccessibilityInfo, "announceForAccessibility")
      .mockImplementation(() => undefined);
    await render(<TextField helper="It is public." label="Display name" />);
    expect(announce).not.toHaveBeenCalled();
    expect(screen.getByLabelText("Display name").props.accessibilityHint).toBe("It is public.");

    await screen.rerender(
      <TextField error="Choose another name." helper="It is public." label="Display name" />,
    );
    const alert = screen.getByRole("alert");
    expect(alert).toHaveTextContent("Choose another name.");
    expect(alert.props.accessibilityLiveRegion).toBe("assertive");
    expect(announce.mock.calls).toEqual([["Choose another name."]]);
    expect(screen.getByLabelText("Display name").props.accessibilityHint).toBe(
      "Choose another name. It is public.",
    );
    // The icon and the thicker border say it too, not only the color.
    expect(screen.getByTestId("icon-triangle-alert", HIDDEN)).toBeTruthy();
    expect(flat(screen.getByTestId("field-box"))).toMatchObject({
      borderColor: colors.statusDanger,
      borderWidth: 2,
    });
  });

  it("does not announce twice where the live region does it", async () => {
    jest.replaceProperty(Platform, "OS", "android");
    const announce = jest.spyOn(AccessibilityInfo, "announceForAccessibility");
    await render(<TextField error="Choose another name." label="Display name" />);
    expect(announce).not.toHaveBeenCalled();
  });

  it("reads the counter in words", async () => {
    await render(<TextField counter={{ count: 501, max: 500 }} label="Your argument" multiline />);
    const counter = screen.getByLabelText("501 of 500 characters");
    expect(counter).toHaveTextContent("501 / 500");
    expect(flat(counter).color).toBe(colors.statusDanger);
  });

  it("leaves autofill, paste and secure entry to the platform", async () => {
    await render(
      <TextField
        autoComplete="current-password"
        label="Password"
        secureTextEntry
        textContentType="password"
      />,
    );
    const { props } = screen.getByLabelText("Password");
    expect(props).toMatchObject({
      autoComplete: "current-password",
      secureTextEntry: true,
      textContentType: "password",
    });
    expect(props.contextMenuHidden).toBeUndefined();
  });

  it("shows focus on the box and says when it is disabled", async () => {
    await render(<TextField label="Username" />);
    await fireEvent(screen.getByLabelText("Username"), "focus");
    expect(flat(screen.getByTestId("field-box")).outlineWidth).toBe(2);
    await fireEvent(screen.getByLabelText("Username"), "blur");
    expect(flat(screen.getByTestId("field-box")).outlineWidth).toBeUndefined();
    await screen.rerender(<TextField editable={false} label="Username" />);
    expect(screen.getByLabelText("Username")).toBeDisabled();
  });
});

describe("Option", () => {
  it("is a radio of a named group when one can be chosen", async () => {
    const onPress = jest.fn();
    await render(
      <OptionGroup choice="one" error="Choose a position." label="Your position" testID="group">
        <Option choice="one" onPress={onPress} position="PARTIAL" selected />
        <Option choice="one" onPress={onPress} position="OPPOSE" selected={false} />
      </OptionGroup>,
    );
    const group = screen.getByTestId("group");
    expect(group.props).toMatchObject({
      accessibilityLabel: "Your position",
      accessibilityRole: "radiogroup",
    });
    expect(flat(group).gap).toBeGreaterThanOrEqual(8);
    expect(screen.getByRole("radio", { name: "Partly support" })).toBeChecked();
    const other = screen.getByRole("radio", { name: "Oppose" });
    expect(other).not.toBeChecked();
    expect(screen.getByRole("alert")).toHaveTextContent("Choose a position.");
    await fireEvent.press(other);
    expect(onPress).toHaveBeenCalledTimes(1);
  });

  it("changes the icon, the weight and the border, not only the color", async () => {
    await render(<Option choice="one" label="Spam" onPress={jest.fn()} selected={false} />);
    expect(screen.getByTestId("icon-circle", HIDDEN)).toBeTruthy();
    const before = flat(screen.getByRole("radio", { name: "Spam" }));
    const weight = flat(screen.getByText("Spam")).fontWeight;
    await screen.rerender(<Option choice="one" label="Spam" onPress={jest.fn()} selected />);
    expect(screen.getByTestId("icon-circle-dot", HIDDEN)).toBeTruthy();
    const after = flat(screen.getByRole("radio", { name: "Spam" }));
    expect(after.borderWidth).toBeGreaterThan(before.borderWidth as number);
    expect(flat(screen.getByText("Spam")).fontWeight).not.toBe(weight);
    // Border and padding add up alike, so nothing moves.
    for (const side of ["paddingHorizontal", "paddingVertical"])
      expect((after[side] as number) + (after.borderWidth as number)).toBe(
        (before[side] as number) + (before.borderWidth as number),
      );
  });

  it("is a checkbox when many can be chosen, and ignores presses when disabled", async () => {
    const onPress = jest.fn();
    await render(<Option choice="many" disabled label="Science" onPress={onPress} selected />);
    const option = screen.getByRole("checkbox", { name: "Science" });
    expect(option).toBeChecked();
    expect(option).toBeDisabled();
    await fireEvent.press(option);
    expect(onPress).not.toHaveBeenCalled();
  });
});

describe("positions", () => {
  it.each(POSITION_VALUES)("shows %s with a shape, a name and a color", async (position) => {
    const { name, does, accent } = POSITIONS[position];
    await render(
      <>
        <PositionTag position={position} />
        <ChipGroup label="Filter">
          <Chip onPress={jest.fn()} position={position} selected />
        </ChipGroup>
      </>,
    );
    const texts = screen.getAllByText(new RegExp(`^(${does}|${name})$`));
    expect(texts).toHaveLength(2);
    expect(flat(texts[0]).color).toBe(colors[accent]);
    expect(screen.getAllByTestId(`position-marker-${position}`, HIDDEN)).toHaveLength(2);
    expect(screen.getByRole("tab", { name })).toBeSelected();
  });

  it("gives each position its own shape", async () => {
    const shapes = new Set<string>();
    for (const position of POSITION_VALUES) {
      const view = await render(<PositionTag position={position} />);
      const drawing = JSON.stringify(screen.getByTestId(`position-marker-${position}`, HIDDEN));
      shapes.add(
        drawing.replace(/"(?:fill|stroke|payload|testID)":(?:\{[^}]*\}|"[^"]*"|\d+)/g, ""),
      );
      await view.unmount();
    }
    expect(shapes.size).toBe(POSITION_VALUES.length);
  });
});

describe("rows, notices and tags", () => {
  it("reads the detail of a menu row as its value", async () => {
    const onPress = jest.fn();
    await render(
      <MenuRow
        detail="On · 3 areas"
        icon="sliders-horizontal"
        label="Personalization"
        onPress={onPress}
      />,
    );
    const row = screen.getByRole("button", { name: "Personalization" });
    expect(row).toHaveAccessibilityValue({ text: "On · 3 areas" });
    expect(flat(row).minHeight).toBeGreaterThanOrEqual(MIN_TOUCH_TARGET);
    await fireEvent.press(row);
    expect(onPress).toHaveBeenCalledTimes(1);
  });

  it("draws no chevron on a row that opens nothing", async () => {
    await render(
      <MenuRow icon="log-out" label="Sign out" last onPress={jest.fn()} tone="danger" />,
    );
    expect(screen.getByRole("button", { name: "Sign out" })).toBeTruthy();
    expect(screen.queryByTestId("icon-chevron-right", HIDDEN)).toBeNull();
  });

  it("is a link, or a button that says whether it is expanded", async () => {
    await render(<LinkRow label="Open this Perspective" onPress={jest.fn()} />);
    const link = screen.getByRole("link", { name: "Open this Perspective" });
    expect(flat(link).minHeight).toBe(MIN_TOUCH_TARGET);
    await screen.rerender(<LinkRow expanded={false} label="Cited" onPress={jest.fn()} />);
    expect(screen.getByRole("button", { name: "Cited" })).toBeCollapsed();
    await screen.rerender(<LinkRow expanded label="Cited" onPress={jest.fn()} />);
    expect(screen.getByRole("button", { name: "Cited" })).toBeExpanded();
  });

  it("announces a notice only when asked", async () => {
    await render(<Notice icon="info" message="Your session has ended." tone="quiet" />);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(
      screen.getByText("Your session has ended.").props.accessibilityLiveRegion,
    ).toBeUndefined();
    await screen.rerender(
      <Notice announce="alert" icon="triangle-alert" message="Not published." tone="danger" />,
    );
    expect(screen.getByRole("alert")).toHaveTextContent("Not published.");
  });

  it("marks text written by the system in words and with a dashed outline", async () => {
    await render(<SystemTag />);
    expect(screen.getByText("System label · not written by a person")).toBeTruthy();
    expect(JSON.stringify(screen.toJSON())).toContain('"borderStyle":"dashed"');
  });
});

it("never stops text from wrapping", async () => {
  await render(
    <>
      <Option choice="one" position="UNDECIDED" onPress={jest.fn()} selected />
      <Chip label="All" onPress={jest.fn()} selected={false} />
      <MenuRow detail="Detail" icon="user" label="Display name" onPress={jest.fn()} />
      <Notice icon="info" message="Message" title="Title" />
      <PositionTag position="SUPPORT" />
      <SystemTag />
    </>,
  );
  for (const text of screen.getAllByText(/./)) expect(text.props.numberOfLines).toBeUndefined();
  for (const role of ["radio", "tab", "button"] as const)
    for (const control of screen.getAllByRole(role)) expect(flat(control).height).toBeUndefined();
});
