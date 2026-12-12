import { expect, test } from "vitest";

import { config } from "../lib/config";

test("config falls back to the local payments stub", () => {
  expect(config.paymentsUrl).toContain("localhost");
});
