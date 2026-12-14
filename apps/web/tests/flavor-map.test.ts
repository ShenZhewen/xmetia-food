import { describe, expect, it } from "vitest";
import {
  formatMarkerLabel,
  getMapLabelBox,
  geometryToSvgPath,
  isWithinChinaBounds,
  isWithinMapBounds,
  placeMapLabels,
  projectToMap,
} from "../src/lib/flavor-map";

describe("flavor map projection", () => {
  it("filters China and world markers with the selected bounds", () => {
    expect(isWithinChinaBounds(39.9042, 116.4074)).toBe(true);
    expect(isWithinMapBounds(39.9042, 116.4074, "china")).toBe(true);
    expect(isWithinMapBounds(35.6762, 139.6503, "china")).toBe(false);
    expect(isWithinMapBounds(35.6762, 139.6503, "world")).toBe(true);
    expect(isWithinMapBounds(40.7128, -74.006, "china")).toBe(false);
    expect(isWithinMapBounds(40.7128, -74.006, "world")).toBe(true);
    expect(isWithinMapBounds(Number.NaN, 116.4074, "world")).toBe(false);
  });

  it("keeps projection direction consistent in China and world views", () => {
    const beijing = projectToMap(39.9042, 116.4074, "china");
    const urumqi = projectToMap(43.8256, 87.6168, "china");
    const haikou = projectToMap(20.044, 110.1999, "china");
    expect(beijing.x).toBeGreaterThan(urumqi.x);
    expect(beijing.y).toBeLessThan(haikou.y);

    const tokyo = projectToMap(35.6762, 139.6503, "world");
    const newYork = projectToMap(40.7128, -74.006, "world");
    const sydney = projectToMap(-33.8688, 151.2093, "world");
    expect(tokyo.x).toBeGreaterThan(newYork.x);
    expect(sydney.y).toBeGreaterThan(tokyo.y);
  });

  it("converts country geometry to a closed SVG path", () => {
    const path = geometryToSvgPath(
      {
        type: "Polygon",
        coordinates: [
          [
            [100, 20],
            [110, 20],
            [110, 30],
            [100, 30],
            [100, 20],
          ],
        ],
      },
      "china",
    );
    expect(path.startsWith("M")).toBe(true);
    expect(path.endsWith("Z")).toBe(true);
    expect(path.match(/M/g)).toHaveLength(1);
  });

  it("splits rings that cross the antimeridian", () => {
    const path = geometryToSvgPath(
      {
        type: "Polygon",
        coordinates: [
          [
            [170, 10],
            [179, 10],
            [179, 12],
            [-179, 12],
            [-179, 10],
            [-170, 12],
            [-170, 8],
            [170, 8],
            [170, 10],
          ],
        ],
      },
      "world",
    );
    expect(path.match(/M/g)).toHaveLength(2);
  });

  it("uses city names for city markers and avoids overlapping labels", () => {
    const marker = {
      province: "浙江省",
      city: "杭州市",
      precision: "province" as const,
      dish_count: 2,
      latitude: 30.27,
      longitude: 120.15,
    };
    expect(formatMarkerLabel(marker, "china")).toBe("杭州 (2)");
    expect(formatMarkerLabel(marker, "world")).toBe("中国 · 杭州 (2)");
    expect(
      formatMarkerLabel(
        {
          province: "华北",
          city: "华北家常",
          precision: "province",
          dish_count: 13,
        },
        "china",
      ),
    ).toBe("华北 (13)");

    const markers = [
      { id: "jiangsu", x: 650, y: 343, text: "江苏 (1)" },
      { id: "jiangnan", x: 659.5, y: 372.9, text: "江南 (1)" },
      { id: "hangzhou", x: 659.4, y: 372.95, text: "杭州 (2)", priority: true },
      { id: "ningbo", x: 677.6, y: 378.5, text: "宁波 (2)" },
    ];
    const placements = placeMapLabels(markers);
    const boxes = markers.map((item) =>
      getMapLabelBox(item.text, placements.get(item.id)!),
    );

    for (let left = 0; left < boxes.length; left++) {
      for (let right = left + 1; right < boxes.length; right++) {
        const a = boxes[left];
        const b = boxes[right];
        const overlaps = !(
          a.right <= b.left ||
          b.right <= a.left ||
          a.bottom <= b.top ||
          b.bottom <= a.top
        );
        expect(overlaps).toBe(false);
      }
    }
  });
});
