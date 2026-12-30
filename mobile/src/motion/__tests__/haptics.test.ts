import * as Haptics from "expo-haptics";
import { Platform } from "react-native";

import { confirmHaptic, publishedHaptic } from "@/motion/haptics";

jest.mock("expo-haptics", () => ({
  ...jest.requireActual<object>("expo-haptics"),
  impactAsync: jest.fn(async () => undefined),
  notificationAsync: jest.fn(async () => undefined),
}));

const impact = jest.mocked(Haptics.impactAsync);
const notification = jest.mocked(Haptics.notificationAsync);
const platform = Platform.OS;

afterEach(() => {
  Platform.OS = platform;
  jest.clearAllMocks();
});

it("is light for a confirmed save or mark, and success for a published Opinion", () => {
  confirmHaptic();
  expect(impact.mock.calls).toEqual([["light"]]);
  publishedHaptic();
  expect(notification.mock.calls).toEqual([["success"]]);
});

it("does nothing on the web", () => {
  Platform.OS = "web";
  confirmHaptic();
  publishedHaptic();
  expect(impact).not.toHaveBeenCalled();
  expect(notification).not.toHaveBeenCalled();
});

it("hides every failure from the reader", async () => {
  impact.mockRejectedValueOnce(new Error("no vibrator"));
  expect(confirmHaptic).not.toThrow();
  notification.mockImplementationOnce(() => {
    throw new Error("no native module");
  });
  expect(publishedHaptic).not.toThrow();
  // An unhandled rejection would fail this test.
  await new Promise((resolve) => setTimeout(resolve, 0));
});
