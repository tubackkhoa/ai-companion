import { describe, expect, it } from "vitest";

import { formatBytes, ms, relativeTime } from "./format";
import { looksVietnamese } from "./lang";

describe("format", () => {
  const now = new Date("2026-12-11T12:00:00Z");
  it("relativeTime", () => {
    expect(relativeTime("2026-12-11T11:59:50Z", now)).toBe("just now");
    expect(relativeTime("2026-12-11T11:30:00Z", now)).toBe("30m ago");
    expect(relativeTime("2026-12-11T09:00:00Z", now)).toBe("3h ago");
    expect(relativeTime("2026-12-09T12:00:00Z", now)).toBe("2d ago");
  });
  it("formatBytes / ms", () => {
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(2048)).toBe("2 KB");
    expect(formatBytes(3 * 1024 * 1024)).toBe("3.0 MB");
    expect(ms(412.6)).toBe("413 ms");
    expect(ms(undefined)).toBeNull();
  });
  it("looksVietnamese", () => {
    expect(looksVietnamese("Hôm nay mình mệt")).toBe(true);
    expect(looksVietnamese("I'm tired today")).toBe(false);
  });
});
