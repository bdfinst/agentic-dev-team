import { expect, test } from "vitest";

import { post } from "../src/core/journal";

test("an unbalanced entry is rejected", () => {
  expect(() => post([{ account: "cash", minor: 100 }], "2026-01-31")).toThrow();
});
