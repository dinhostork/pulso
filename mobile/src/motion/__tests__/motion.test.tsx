import { act, fireEvent, render, screen } from "@testing-library/react-native";
import * as SplashScreen from "expo-splash-screen";
import { Pressable, Text } from "react-native";
import { getAnimatedStyle } from "react-native-reanimated";

import { GrowX } from "@/motion/GrowX";
import { Opening } from "@/motion/Opening";
import { Selected } from "@/motion/Selected";
import { CrossFade, EnterExit } from "@/motion/Swap";
import { DURATION, REVEAL_STAGGER } from "@/motion/tokens";

jest.mock("expo", () => ({
  ...jest.requireActual<object>("expo"),
  isRunningInExpoGo: () => false,
}));
jest.mock("expo-splash-screen", () => ({ setOptions: jest.fn() }));

let mockReduced = false;
jest.mock("@/theme", () => ({
  ...jest.requireActual<object>("@/theme"),
  useReducedMotion: () => mockReduced,
}));

const HIDDEN = { includeHiddenElements: true };
const FRAME = 17;

/** The animated look of the nearest animated parent of an element, or of itself. */
function look(testID: string): { opacity?: number; scale?: number; scaleX?: number; y?: number } {
  let node = screen.getByTestId(testID, HIDDEN);
  while (node.parent && !("jestAnimatedStyle" in node.props)) node = node.parent;
  const style = getAnimatedStyle(node as never) as {
    opacity?: number;
    transform?: Record<string, number>[];
  };
  const { translateY: y, ...rest } = Object.assign({}, ...(style.transform ?? []));
  return { ...rest, ...(y === undefined ? {} : { y }), opacity: style.opacity };
}

const advance = (time: number) => act(async () => jest.advanceTimersByTime(time));

beforeEach(() => {
  mockReduced = false;
  jest.useFakeTimers();
});
afterEach(() => jest.useRealTimers());

function Content({ id, onPress }: { id: string; onPress?: () => void }) {
  return (
    <Pressable accessibilityRole="button" onPress={onPress} testID={id}>
      <Text>{id}</Text>
    </Pressable>
  );
}

describe("CrossFade", () => {
  it("starts at the final look, without an entry", async () => {
    await render(
      <CrossFade id="loading">
        <Content id="loading" />
      </CrossFade>,
    );
    expect(look("loading").opacity).toBe(1);
  });

  it("gives taps and the screen reader to the new content at once", async () => {
    const onPress = jest.fn();
    const old = jest.fn();
    await render(
      <CrossFade id="loading">
        <Content id="loading" onPress={old} />
      </CrossFade>,
    );
    await screen.rerender(
      <CrossFade id="story">
        <Content id="story" onPress={onPress} />
      </CrossFade>,
    );
    expect(look("story").opacity).toBeLessThan(1);
    await fireEvent.press(screen.getByRole("button", { name: "story" }));
    expect(onPress).toHaveBeenCalledTimes(1);

    // The old content only fades: it is out of the accessibility tree and inert.
    expect(screen.queryByTestId("loading")).toBeNull();
    await fireEvent.press(screen.getByTestId("loading", HIDDEN));
    expect(old).not.toHaveBeenCalled();

    await advance(DURATION.loadingToContent + 2 * FRAME);
    expect(look("story").opacity).toBe(1);
    expect(screen.queryByTestId("loading", HIDDEN)).toBeNull();
  });

  it("can be interrupted, and continues from where it stopped", async () => {
    const view = (id: string) => (
      <CrossFade id={id} kind="view">
        <Content id={id} />
      </CrossFade>
    );
    await render(view("latest"));
    await screen.rerender(view("for-you"));
    await advance(4 * FRAME);
    const stopped = look("latest").opacity as number;
    expect(stopped).toBeGreaterThan(0);
    expect(stopped).toBeLessThan(1);

    await screen.rerender(view("latest"));
    expect(look("latest").opacity).toBeCloseTo(stopped, 1);
    expect(screen.getByRole("button", { name: "latest" })).toBeTruthy();
    await advance(DURATION.base + 2 * FRAME);
    expect(look("latest").opacity).toBe(1);
    expect(screen.queryByTestId("for-you", HIDDEN)).toBeNull();
  });

  it("only updates the content that keeps its id", async () => {
    const view = (text: string) => (
      <CrossFade id="story">
        <Text testID="text">{text}</Text>
      </CrossFade>
    );
    await render(view("one"));
    await screen.rerender(view("two"));
    expect(screen.getByTestId("text")).toHaveTextContent("two");
    expect(look("text").opacity).toBe(1);
  });
});

describe("EnterExit", () => {
  const view = (dismissed: boolean) => (
    <EnterExit id={dismissed ? "undo" : "card"}>
      <Content id={dismissed ? "undo" : "card"} />
    </EnterExit>
  );

  it("leaves faster than it enters", async () => {
    await render(view(false));
    await screen.rerender(view(true));
    expect(look("undo").y).toBeGreaterThan(0);
    await advance(DURATION.fast + FRAME);
    expect(screen.queryByTestId("card", HIDDEN)).toBeNull();
    expect(look("undo").opacity).toBeLessThan(1);
    await advance(DURATION.base);
    expect(look("undo")).toEqual({ opacity: 1, y: 0 });
  });

  it("changes directly with reduced motion", async () => {
    mockReduced = true;
    await render(view(false));
    await screen.rerender(view(true));
    expect(look("undo")).toEqual({ opacity: 1, y: 0 });
    expect(screen.queryByTestId("card", HIDDEN)).toBeNull();
  });
});

describe("GrowX", () => {
  it("grows by row, and ends at the final width", async () => {
    await render(
      <>
        <GrowX testID="first" />
        <GrowX index={3} testID="fourth" />
      </>,
    );
    expect(look("first").scaleX).toBe(0);
    await advance(3 * REVEAL_STAGGER);
    expect(look("first").scaleX).toBeGreaterThan(0);
    expect(look("fourth").scaleX).toBe(0);
    await advance(DURATION.reveal + 3 * FRAME);
    expect(look("first").scaleX).toBe(1);
    expect(look("fourth").scaleX).toBe(1);
  });

  it("is ready at once with reduced motion", async () => {
    mockReduced = true;
    await render(<GrowX index={3} testID="bar" />);
    expect(look("bar").scaleX).toBe(1);
  });

  it("stops where it must end when reduced motion turns on midway", async () => {
    await render(<GrowX testID="bar" />);
    await advance(5 * FRAME);
    expect(look("bar").scaleX).toBeLessThan(1);
    mockReduced = true;
    await screen.rerender(<GrowX testID="bar" />);
    await advance(FRAME);
    expect(look("bar").scaleX).toBe(1);
  });
});

describe("Selected", () => {
  it("shows an already selected control without moving", async () => {
    await render(<Selected selected testID="on" />);
    expect(look("on")).toEqual({ opacity: 1, scale: 1 });
  });

  it.each(["mark", "save"] as const)("fills in and leaves (%s)", async (kind) => {
    await render(<Selected kind={kind} selected={false} testID="on" />);
    expect(look("on").opacity).toBe(0);
    await screen.rerender(<Selected kind={kind} selected testID="on" />);
    await advance(DURATION.save + 20 * FRAME);
    expect(look("on")).toEqual({ opacity: 1, scale: 1 });
    await screen.rerender(<Selected kind={kind} selected={false} testID="on" />);
    await advance(DURATION.fast + 2 * FRAME);
    expect(look("on").opacity).toBe(0);
  });

  it("never takes a tap or a name from its control", async () => {
    await render(
      <Selected selected testID="on">
        <Text>Saved</Text>
      </Selected>,
    );
    expect(screen.queryByText("Saved")).toBeNull();
    expect(screen.getByTestId("on", HIDDEN).props.pointerEvents).toBe("none");
  });

  it("changes directly with reduced motion", async () => {
    mockReduced = true;
    await render(<Selected kind="save" selected={false} testID="on" />);
    await screen.rerender(<Selected kind="save" selected testID="on" />);
    await advance(FRAME);
    expect(look("on")).toEqual({ opacity: 1, scale: 1 });
  });
});

describe("Opening", () => {
  /** The distinct scales of the bars and the dot; the tree repeats each one. */
  const scales = () => {
    const found = JSON.stringify(screen.toJSON()).match(/"scaleY?":[\d.]+/g) ?? [];
    return [...new Set(found.map((entry) => Number(entry.split(":")[1])))];
  };

  it("plays once per start, says what is happening, and shows the mark afterwards", async () => {
    const view = (
      <Opening>
        <Text>Restoring your session</Text>
      </Opening>
    );
    const first = await render(view);
    expect(screen.getByRole("image", { name: "Pulso" })).toBeTruthy();
    expect(screen.getByText("Restoring your session")).toBeTruthy();
    // It takes over from the complete mark of the splash screen, which leaves at once.
    expect(scales()).toEqual([1]);
    expect(SplashScreen.setOptions).toHaveBeenCalledWith({ duration: 0, fade: false });
    await advance(2 * DURATION.fast + FRAME);
    expect(scales()).toEqual(expect.arrayContaining([0.15, 0]));
    // The app is ready in the middle of it: the screen just goes.
    await advance(3 * FRAME);
    await first.unmount();
    expect(SplashScreen.setOptions).toHaveBeenLastCalledWith({ duration: 400, fade: true });

    await render(view);
    await advance(2 * DURATION.fast + FRAME);
    expect(scales()).toEqual([1]);
    expect(SplashScreen.setOptions).toHaveBeenCalledTimes(2);
  });
});
