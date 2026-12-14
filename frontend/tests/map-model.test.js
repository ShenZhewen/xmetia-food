const test = require("node:test");
const assert = require("node:assert/strict");

const {
  groupRecipesForMap,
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

test("map precision labels distinguish exact city, broad region, and national dishes", () => {
  assert.equal(precisionLabel("city"), "城市风味");
  assert.equal(precisionLabel("province"), "地域风味");
  assert.equal(precisionLabel("national"), "全国流传");
  assert.equal(precisionLabel("pending"), "待考据");
});
