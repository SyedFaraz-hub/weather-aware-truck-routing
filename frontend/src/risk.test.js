import { describe, expect, it } from "vitest";
import { formatDuration, mergeHeatPoints, worstLevelAtHour } from "./risk";

describe("risk helpers", () => {
  it("formats durations", () => {
    expect(formatDuration(45)).toBe("45m");
    expect(formatDuration(125)).toBe("2h 05m");
  });

  it("merges nearby corridor points keeping the worst level per hour", () => {
    const routes = [
      { heatmap: [{ lat: 40, lon: -100, levels: [0, 2, 1] }] },
      { heatmap: [{ lat: 40.001, lon: -100.001, levels: [1, 0, 3] }, { lat: 41, lon: -99, levels: [0, 0, 0] }] },
    ];
    const merged = mergeHeatPoints(routes);
    expect(merged).toHaveLength(2);
    expect(merged.find((p) => p.lat === 40).levels).toEqual([1, 2, 3]);
  });

  it("finds the worst level at an hour", () => {
    expect(worstLevelAtHour([{ levels: [0, 4] }, { levels: [3, 1] }], 0)).toBe(3);
    expect(worstLevelAtHour([{ levels: [0, 4] }, { levels: [3, 1] }], 1)).toBe(4);
  });
});
