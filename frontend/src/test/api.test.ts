import { describe, expect, it } from "vitest";

import { getApiBaseUrl } from "@/lib/api";

describe("api client", () => {
  it("exposes a string API base URL", () => {
    expect(typeof getApiBaseUrl()).toBe("string");
  });
});
