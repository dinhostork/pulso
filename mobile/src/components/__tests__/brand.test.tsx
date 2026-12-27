import { render, screen } from "@testing-library/react-native";

import { Icon } from "@/components/Icon";
import { Logo } from "@/components/Logo";

import { LUCIDE_ICONS, type IconName } from "../../../assets/icons/lucide/icons";

const HIDDEN = { includeHiddenElements: true };

describe("Icon", () => {
  it("is hidden from screen readers when it is decorative", async () => {
    await render(<Icon name="bookmark" />);
    expect(screen.queryByTestId("icon-bookmark")).toBeNull();
    expect(screen.getByTestId("icon-bookmark", HIDDEN)).toBeTruthy();
  });

  it("is a named image when it carries meaning", async () => {
    await render(<Icon label="Saved" name="bookmark" />);
    expect(screen.getByRole("image", { name: "Saved" })).toBeTruthy();
  });

  it("draws every icon of the set", async () => {
    const names = Object.keys(LUCIDE_ICONS) as IconName[];
    await render(
      <>
        {names.map((name) => (
          <Icon key={name} name={name} />
        ))}
      </>,
    );
    expect(screen.getAllByTestId(/^icon-/, HIDDEN)).toHaveLength(names.length);
  });
});

describe("Logo", () => {
  it.each(["symbol", "full"] as const)("names the %s logo once", async (variant) => {
    await render(<Logo variant={variant} />);
    expect(screen.getAllByRole("image", { name: "Pulso" })).toHaveLength(1);
  });

  it("stays silent beside a title", async () => {
    await render(<Logo decorative />);
    expect(screen.queryByRole("image")).toBeNull();
  });
});
