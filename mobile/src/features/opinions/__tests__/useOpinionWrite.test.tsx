import { router } from "expo-router";
import { act, fireEvent, screen, waitFor } from "expo-router/testing-library";

import { queryKeys } from "@/server-state/query";
import {
  COMPOSE,
  error,
  LIST,
  OPINIONS,
  PARTICIPATION,
  visitComposer,
} from "@/test-utils/opinionComposer";
import { opinionCoreFixtures as f } from "@/test-utils/opinionFixtures";
import { json } from "@/test-utils/readingApp";
import { deferred } from "@/test-utils/stories";

jest.mock("expo-crypto", () => ({
  randomUUID: () => jest.requireActual("node:crypto").randomUUID(),
}));

// Simulate two presses before React commits the disabled state.
let mockRepeatPublish = false;
jest.mock("@/components/Button", () => {
  const { Button } =
    jest.requireActual<typeof import("@/components/Button")>("@/components/Button");
  return {
    Button: (props: import("@/components/Button").ButtonProps) => (
      <Button
        {...props}
        onPress={() => {
          props.onPress();
          if (mockRepeatPublish && props.label === "Publish Opinion") props.onPress();
        }}
      />
    ),
  };
});

async function enterDraft() {
  await fireEvent.press(await screen.findByRole("radio", { name: "Support" }));
  await fireEvent.changeText(screen.getByLabelText("Your argument"), "A distinct draft.");
  return screen.getByRole("button", { name: "Publish Opinion" });
}

const published = {
  ...f.opinion,
  position: "SUPPORT",
  body: "A distinct draft.",
  viewer: f.participationPublished.opinion.viewer,
};
const confirmed = { ...f.participationPublished, position: "SUPPORT", opinion: published };

it("reuses the original request ID after an ambiguous write was not applied", async () => {
  let writes = 0;
  const { app, runtime } = await visitComposer(({ path, method }) => {
    if (path === OPINIONS && method === "POST")
      return ++writes === 1 ? error(502, "server_error") : json(published, 201);
  });
  await fireEvent.press(await enterDraft());
  expect(await screen.findByText("Not published.")).toBeTruthy();
  expect(screen.getByLabelText("Your argument")).toHaveProp("editable", false);
  expect(writes).toBe(1);
  expect(runtime.productCalls.filter((r) => r.path === PARTICIPATION)).toHaveLength(2);
  await fireEvent.press(screen.getByRole("button", { name: "Try again" }));
  await waitFor(() => expect(app.pathname()).toBe(LIST));
  const bodies = runtime.productCalls.filter((r) => r.method === "POST").map((r) => r.body);
  expect(bodies).toHaveLength(2);
  expect(bodies[0]).toEqual(bodies[1]);
});

it("accepts an ambiguous write only when a fresh read confirms the body and position", async () => {
  let committed = false;
  const { app, runtime } = await visitComposer(({ path, method }) => {
    if (path === OPINIONS && method === "POST") {
      committed = true;
      return error(502, "server_error");
    }
    if (path === PARTICIPATION && committed) return json(confirmed);
  });
  await fireEvent.press(await enterDraft());
  await waitFor(() => expect(app.pathname()).toBe(LIST));
  expect(runtime.queryClient.getQueryData(queryKeys.participation("1", "45"))).toEqual(confirmed);
  expect(runtime.productCalls.filter((r) => r.method === "POST")).toHaveLength(1);
});

it("refuses duplicate presses and drops a late write and draft across accounts", async () => {
  const delayed = deferred<Response>();
  const { runtime, app } = await visitComposer(({ path, method }) =>
    path === OPINIONS && method === "POST" ? delayed.promise : undefined,
  );
  const submit = await enterDraft();
  mockRepeatPublish = true;
  try {
    await fireEvent.press(submit);
  } finally {
    mockRepeatPublish = false;
  }
  await waitFor(() =>
    expect(runtime.productCalls.filter((r) => r.method === "POST")).toHaveLength(1),
  );
  expect(screen.getByRole("button", { name: "Publish Opinion" })).toBeBusy();
  expect(screen.getByLabelText("Your argument")).toHaveProp("editable", false);
  expect(runtime.queryClient.getMutationCache().getAll()[0].state.variables).toBeUndefined();
  await act(async () => {
    await runtime.controller.signIn("other", "secret-b");
  });
  if (app.pathname() !== COMPOSE) await act(() => router.push(COMPOSE));
  expect(await screen.findByLabelText("Your argument")).toHaveDisplayValue("");
  await act(() => delayed.resolve(json(published, 201)));
  expect(runtime.queryClient.getQueryData(queryKeys.participation("1", "45"))).toBeUndefined();
  expect(runtime.queryClient.getQueryData(queryKeys.participation("2", "45"))).toEqual(
    f.participationNone,
  );
  expect(app.pathname()).toBe(COMPOSE);
});
