import { act, renderHook } from "@testing-library/react-native";

import { useStayDuringWrite } from "../form";

const mockPrevented: boolean[] = [];
jest.mock("expo-router/react-navigation", () => ({
  usePreventRemove: (prevented: boolean) => mockPrevented.push(prevented),
}));

// Android closed the app when a screen was unblocked and replaced in one frame (#142).
it("navigates one frame after the screen stopped blocking its removal", async () => {
  jest.useFakeTimers();
  const navigate = jest.fn();
  const { result } = await renderHook(() => useStayDuringWrite(true));
  expect(mockPrevented.at(-1)).toBe(true);

  await act(() => result.current(navigate));
  expect(mockPrevented.at(-1)).toBe(false);
  expect(navigate).not.toHaveBeenCalled();

  await act(() => jest.advanceTimersByTime(20));
  expect(navigate).toHaveBeenCalledTimes(1);
  jest.useRealTimers();
});
