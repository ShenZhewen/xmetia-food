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
  const WORLD_BOUNDS = {
    west: -180,
    east: 180,
    south: -60,
    north: 85,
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

  function resolveView(view) {
    return view === "world" ? "world" : "china";
  }

  function boundsForView(view) {
    return resolveView(view) === "world" ? WORLD_BOUNDS : CHINA_BOUNDS;
  }

  function isInsideBounds(latitude, longitude, bounds) {
    return (
      latitude >= bounds.south &&
      latitude <= bounds.north &&
      longitude >= bounds.west &&
      longitude <= bounds.east
    );
  }

  function hasValidLocation(location, options = {}) {
    if (!location || location.precision === "pending") return false;
    const latitude = Number(location.latitude);
    const longitude = Number(location.longitude);
    return (
      Number.isFinite(latitude) &&
      Number.isFinite(longitude) &&
      latitude >= -90 &&
      latitude <= 90 &&
      longitude >= -180 &&
      longitude <= 180 &&
      isInsideBounds(
        latitude,
        longitude,
        boundsForView(options.view || "china"),
      )
    );
  }

  function projectCoordinatesUnclamped(latitude, longitude, options = {}) {
    const bounds = boundsForView(options.view || "china");
    const width = MAP_VIEWBOX.width - MAP_PADDING.left - MAP_PADDING.right;
    const height = MAP_VIEWBOX.height - MAP_PADDING.top - MAP_PADDING.bottom;
    const normalizedX =
      (Number(longitude) - bounds.west) / (bounds.east - bounds.west);
    const normalizedY =
      (bounds.north - Number(latitude)) / (bounds.north - bounds.south);
    return {
      x: MAP_PADDING.left + normalizedX * width,
      y: MAP_PADDING.top + normalizedY * height,
    };
  }

  function projectCoordinates(latitude, longitude, options = {}) {
    const point = projectCoordinatesUnclamped(latitude, longitude, options);
    return {
      x: Math.min(
        MAP_VIEWBOX.width - MAP_PADDING.right,
        Math.max(MAP_PADDING.left, point.x),
      ),
      y: Math.min(
        MAP_VIEWBOX.height - MAP_PADDING.bottom,
        Math.max(MAP_PADDING.top, point.y),
      ),
    };
  }

  function svgNumber(value) {
    return Number(Number(value).toFixed(2)).toString();
  }

  function ringToPath(ring, view) {
    const segments = [[]];
    let previousLongitude = null;
    for (const coordinate of ring || []) {
      const longitude = Number(coordinate?.[0]);
      const latitude = Number(coordinate?.[1]);
      if (!Number.isFinite(longitude) || !Number.isFinite(latitude)) continue;
      if (
        previousLongitude !== null &&
        Math.abs(longitude - previousLongitude) > 180
      ) {
        segments.push([]);
      }
      segments[segments.length - 1].push(
        projectCoordinatesUnclamped(latitude, longitude, { view }),
      );
      previousLongitude = longitude;
    }

    return segments
      .filter((segment) => segment.length >= 3)
      .map((segment) => {
        const commands = segment.map(
          (point, index) =>
            `${index === 0 ? "M" : "L"}${svgNumber(point.x)} ${svgNumber(point.y)}`,
        );
        return `${commands.join(" ")}Z`;
      })
      .join(" ");
  }

  function geometryToPath(geometry, options = {}) {
    const view = resolveView(options.view || "world");
    if (!geometry) return "";
    if (geometry.type === "Polygon") {
      return (geometry.coordinates || [])
        .map((ring) => ringToPath(ring, view))
        .filter(Boolean)
        .join(" ");
    }
    if (geometry.type === "MultiPolygon") {
      return (geometry.coordinates || [])
        .flatMap((polygon) => polygon)
        .map((ring) => ringToPath(ring, view))
        .filter(Boolean)
        .join(" ");
    }
    return "";
  }

  function groupRecipesForMap(recipes, options = {}) {
    const view = resolveView(options.view || "china");
    const groups = new Map();
    for (const recipe of recipes || []) {
      const location = recipe.location;
      if (!hasValidLocation(location, { view })) continue;
      const latitude = Number(location.latitude);
      const longitude = Number(location.longitude);
      const isChina = isInsideBounds(latitude, longitude, CHINA_BOUNDS);
      const country = location.country || (isChina ? "中国" : "");
      const province = location.province || "中国";
      const city = location.city || province;
      const key = [
        country,
        latitude.toFixed(2),
        longitude.toFixed(2),
        province,
        city,
        location.precision,
      ].join("|");
      if (!groups.has(key)) {
        const localLabel =
          location.precision === "national" ? "全国流传" : city || province;
        const label =
          view === "world"
            ? [country, localLabel]
                .filter(
                  (value, index, values) =>
                    value && values.indexOf(value) === index,
                )
                .join(" · ")
            : localLabel;
        groups.set(key, {
          key,
          label,
          country,
          countryCode: location.country_code || "",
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
      const point = projectCoordinates(marker.latitude, marker.longitude, {
        view,
      });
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
    WORLD_BOUNDS,
    geometryToPath,
    groupRecipesForMap,
    hasValidLocation,
    precisionLabel,
    projectCoordinates,
  };
});
