(function attachMapModel(root, factory) {
  const model = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = model;
  } else {
    root.XmetaiMapModel = model;
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function createMapModel() {
  const MAP_VIEWBOX = { width: 900, height: 600 };
  const CHINA_BOUNDS = {
    west: 73,
    east: 135,
    south: 17,
    north: 54,
  };
  const MAP_PADDING = { left: 48, right: 48, top: 42, bottom: 42 };

  const PRECISION_LABELS = {
    city: "城市风味",
    province: "地域风味",
    national: "全国流传",
    pending: "待考据",
  };

  function precisionLabel(precision) {
    return PRECISION_LABELS[precision] || PRECISION_LABELS.pending;
  }

  function hasValidLocation(location) {
    if (!location || location.precision === "pending") return false;
    const latitude = Number(location.latitude);
    const longitude = Number(location.longitude);
    return (
      Number.isFinite(latitude) &&
      Number.isFinite(longitude) &&
      latitude >= CHINA_BOUNDS.south &&
      latitude <= CHINA_BOUNDS.north &&
      longitude >= CHINA_BOUNDS.west &&
      longitude <= CHINA_BOUNDS.east
    );
  }

  function projectCoordinates(latitude, longitude) {
    const width = MAP_VIEWBOX.width - MAP_PADDING.left - MAP_PADDING.right;
    const height = MAP_VIEWBOX.height - MAP_PADDING.top - MAP_PADDING.bottom;
    const normalizedX =
      (Number(longitude) - CHINA_BOUNDS.west) /
      (CHINA_BOUNDS.east - CHINA_BOUNDS.west);
    const normalizedY =
      (CHINA_BOUNDS.north - Number(latitude)) /
      (CHINA_BOUNDS.north - CHINA_BOUNDS.south);
    return {
      x: MAP_PADDING.left + Math.min(1, Math.max(0, normalizedX)) * width,
      y: MAP_PADDING.top + Math.min(1, Math.max(0, normalizedY)) * height,
    };
  }

  function groupRecipesForMap(recipes) {
    const groups = new Map();
    for (const recipe of recipes || []) {
      const location = recipe.location;
      if (!hasValidLocation(location)) continue;
      const latitude = Number(location.latitude);
      const longitude = Number(location.longitude);
      const province = location.province || "中国";
      const city = location.city || province;
      const key = [
        latitude.toFixed(2),
        longitude.toFixed(2),
        province,
        city,
        location.precision,
      ].join("|");
      if (!groups.has(key)) {
        groups.set(key, {
          key,
          label:
            location.precision === "national"
              ? "全国流传"
              : city || province,
          province,
          city,
          precision: location.precision,
          precisionLabel: precisionLabel(location.precision),
          latitude,
          longitude,
          note: location.note || "",
          recipes: [],
        });
      }
      groups.get(key).recipes.push(recipe);
    }

    const markers = Array.from(groups.values()).sort((left, right) => {
      if (left.longitude !== right.longitude) {
        return left.longitude - right.longitude;
      }
      if (left.latitude !== right.latitude) {
        return right.latitude - left.latitude;
      }
      return left.label.localeCompare(right.label, "zh-CN");
    });

    markers.forEach((marker, index) => {
      marker.id = `marker-${index + 1}`;
      const point = projectCoordinates(marker.latitude, marker.longitude);
      marker.x = point.x;
      marker.y = point.y;
      marker.recipes.sort(
        (left, right) =>
          Number(left.published_rank || 99) -
            Number(right.published_rank || 99) ||
          String(left.name).localeCompare(String(right.name), "zh-CN"),
      );
    });
    return markers;
  }

  return {
    CHINA_BOUNDS,
    MAP_VIEWBOX,
    groupRecipesForMap,
    hasValidLocation,
    precisionLabel,
    projectCoordinates,
  };
});
