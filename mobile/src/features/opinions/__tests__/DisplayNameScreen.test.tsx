import { fireEvent, screen, waitFor } from "expo-router/testing-library";

import { COMPOSE, DISPLAY_NAME, error, PROFILE, visitComposer } from "@/test-utils/opinionComposer";
import { json } from "@/test-utils/readingApp";

it("requires a display name on first entry and applies the confirmed profile in the same session", async () => {
  const { app, runtime } = await visitComposer(
    ({ path, method }) =>
      path === PROFILE && method === "PATCH"
        ? json({ id: "1", username: "reader", display_name: "Public name" })
        : undefined,
    null,
  );
  await waitFor(() => expect(app.pathname()).toBe(DISPLAY_NAME));
  const epoch = runtime.controller.sessionEpoch();
  expect(screen.getByRole("button", { name: "Save display name" })).toBeDisabled();
  await fireEvent.changeText(screen.getByLabelText("Display name"), "Public name");
  await fireEvent.press(screen.getByRole("button", { name: "Save display name" }));
  await waitFor(() => expect(app.pathname()).toBe(COMPOSE));
  expect(runtime.controller.snapshot()).toMatchObject({ account: { display_name: "Public name" } });
  expect(runtime.controller.sessionEpoch()).toBe(epoch);
});

it("reads display-name errors from the server and leaves the user on the form", async () => {
  const { app } = await visitComposer(
    ({ path, method }) =>
      path === PROFILE && method === "PATCH"
        ? json(
            {
              code: "validation_error",
              detail: "Invalid input.",
              fields: { display_name: ["This display name is reserved."] },
            },
            400,
          )
        : error(404, "not_found"),
    null,
    DISPLAY_NAME,
  );
  await fireEvent.changeText(await screen.findByLabelText("Display name"), "admin");
  await fireEvent.press(screen.getByRole("button", { name: "Save display name" }));
  expect(await screen.findByText("This display name is reserved.")).toBeTruthy();
  expect(app.pathname()).toBe(DISPLAY_NAME);
});
