import { render, screen, within } from "@testing-library/react-native";
import { StyleSheet } from "react-native";

import { ComponentGallery } from "@/dev/ComponentGallery";
import { palettes } from "@/theme";

it("shows every component in both themes, whatever the system uses", async () => {
  await render(<ComponentGallery />);
  for (const scheme of ["light", "dark"] as const) {
    const theme = screen.getByTestId(`gallery-${scheme}`);
    expect(StyleSheet.flatten(theme.props.style).backgroundColor).toBe(palettes[scheme].bgCanvas);
    expect(within(theme).getByRole("button", { name: "Confirm deletion" })).toBeTruthy();
    expect(within(theme).getAllByRole("radio")).toHaveLength(6);
  }
});
