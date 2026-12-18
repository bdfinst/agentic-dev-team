import { expect, test } from "vitest";

import { SaySchema } from "../src/schemas/say";

test("an empty room name is rejected", () => {
  expect(SaySchema.safeParse({ room: "", text: "hi" }).success).toBe(false);
});
