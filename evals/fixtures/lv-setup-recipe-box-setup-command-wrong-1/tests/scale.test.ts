import { expect, test } from "vitest";

import { scaleAmount } from "../src/lib/scale";

test("scales two servings up to four", () => {
  expect(scaleAmount(1.5, 2, 4)).toBe(3);
});
