const test = require("node:test");
const assert = require("node:assert/strict");

const {
  geometryToPath,
  groupRecipesForMap,
  hasValidLocation,
  precisionLabel,
  projectCoordinates,
} = require("../map-model.js");

function recipe(id, latitude, longitude, options = {}) {
  return {
    id,
    name: options.name || id,
    icon: options.icon || "🍲",
    cuisine: options.cuisine || "家常菜",
    location: {
      country: options.country || "",
      province: options.province || "四川",
      city: options.city || "成都",
      latitude,
      longitude,
      precision: options.precision || "city",
      note: "",
    },
  };
}

test("same-coordinate recipes become one selectable map marker", () => {
  const markers = groupRecipesForMap([
    recipe("mapo", 30.657, 104.066, { name: "麻婆豆腐" }),
    recipe("gongbao", 30.657, 104.066, { name: "宫保鸡丁" }),
  ]);

  assert.equal(markers.length, 1);
  assert.equal(markers[0].recipes.length, 2);
  assert.equal(markers[0].label, "成都");
  assert.match(markers[0].id, /^marker-/);
});

test("recipes without valid coordinates stay out of map markers", () => {
  const pending = recipe("pending", null, null, {
    precision: "pending",
  });
  const markers = groupRecipesForMap([pending]);

  assert.deepEqual(markers, []);
});

test("world view includes global recipes with country-qualified labels", () => {
  const markers = groupRecipesForMap(
    [
      recipe("mapo", 30.657, 104.066, { name: "麻婆豆腐" }),
      recipe("curry", 35.6762, 139.6503, {
        name: "日式咖喱",
        country: "日本",
        province: "东京都",
        city: "东京",
      }),
    ],
    { view: "world" },
  );

  assert.deepEqual(
    markers.map((marker) => marker.label),
    ["中国 · 成都", "日本 · 东京"],
  );
  assert.equal(markers[1].country, "日本");
  assert.equal(markers[1].recipes[0].name, "日式咖喱");
});

test("China view excludes recipes located outside China", () => {
  const markers = groupRecipesForMap(
    [
      recipe("curry", 35.6762, 139.6503, {
        name: "日式咖喱",
        country: "日本",
        province: "东京都",
        city: "东京",
      }),
    ],
    { view: "china" },
  );

  assert.deepEqual(markers, []);
});

test("world validation accepts global coordinates and rejects impossible values", () => {
  assert.equal(
    hasValidLocation({ latitude: 37.7749, longitude: -122.4194 }, { view: "world" }),
    true,
  );
  assert.equal(
    hasValidLocation({ latitude: 37.7749, longitude: -122.4194 }, { view: "china" }),
    false,
  );
  assert.equal(
    hasValidLocation({ latitude: 10, longitude: 181 }, { view: "world" }),
    false,
  );
});

test("map projection keeps China inbounds and places east and north correctly", () => {
  const west = projectCoordinates(35, 75);
  const east = projectCoordinates(35, 130);
  const north = projectCoordinates(50, 104);
  const south = projectCoordinates(20, 104);

  assert.ok(east.x > west.x);
  assert.ok(north.y < south.y);
  for (const point of [west, east, north, south]) {
    assert.ok(point.x >= 0 && point.x <= 900);
    assert.ok(point.y >= 0 && point.y <= 600);
  }
});

test("world projection places Tokyo east of New York and Sydney to the south", () => {
  const newYork = projectCoordinates(40.7128, -74.006, { view: "world" });
  const tokyo = projectCoordinates(35.6762, 139.6503, { view: "world" });
  const sydney = projectCoordinates(-33.8688, 151.2093, { view: "world" });

  assert.ok(newYork.x > 100);
  assert.ok(tokyo.x > newYork.x);
  assert.ok(sydney.y > newYork.y);
});

test("GeoJSON polygons become closed SVG paths using the selected view", () => {
  const path = geometryToPath(
    {
      type: "Polygon",
      coordinates: [
        [
          [100, 20],
          [110, 20],
          [110, 30],
          [100, 20],
        ],
      ],
    },
    { view: "world" },
  );

  assert.match(path, /^M\d/);
  assert.equal((path.match(/M/g) || []).length, 1);
  assert.match(path, /Z$/);
});

test("GeoJSON paths remain outside the viewport for SVG to clip", () => {
  const path = geometryToPath(
    {
      type: "Polygon",
      coordinates: [
        [
          [10, 10],
          [20, 10],
          [20, 20],
          [10, 10],
        ],
      ],
    },
    { view: "china" },
  );

  assert.match(path, /M-/);
});

test("map precision labels distinguish exact city, broad region, and national dishes", () => {
  assert.equal(precisionLabel("city"), "城市风味");
  assert.equal(precisionLabel("province"), "地域风味");
  assert.equal(precisionLabel("national"), "全国流传");
  assert.equal(precisionLabel("pending"), "待考据");
});
