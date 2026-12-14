export type FlavorMapView = "china" | "world";

type Position = number[];
type LinearRing = Position[];

interface PolygonGeometry {
  type: "Polygon";
  coordinates: LinearRing[];
}

interface MultiPolygonGeometry {
  type: "MultiPolygon";
  coordinates: LinearRing[][];
}

export type CountryGeometry = PolygonGeometry | MultiPolygonGeometry;

export interface CountryFeature {
  type: "Feature";
  properties?: {
    ADMIN?: string;
    NAME?: string;
    ISO_A2?: string;
  };
  geometry: CountryGeometry;
}

export interface CountryFeatureCollection {
  type: "FeatureCollection";
  features: CountryFeature[];
}

export interface MapMarkerLabelSource {
  province: string;
  city: string;
  latitude?: number;
  longitude?: number;
  precision: "city" | "province" | "national";
  dish_count: number;
  country?: string;
}

export interface MapLabelMarkerInput {
  id: string;
  x: number;
  y: number;
  text: string;
  priority?: boolean;
}

export interface MapLabelPlacement {
  x: number;
  y: number;
  textAnchor: "start" | "middle" | "end";
}

export const MAP_VIEWBOX = { width: 900, height: 600 } as const;

const CHINA_BOUNDS = {
  west: 73,
  east: 135,
  south: 17,
  north: 54,
} as const;

const WORLD_BOUNDS = {
  west: -180,
  east: 180,
  south: -60,
  north: 85,
} as const;

const MAP_PADDING = {
  left: 48,
  right: 48,
  top: 42,
  bottom: 42,
} as const;

function resolveView(view: FlavorMapView): FlavorMapView {
  return view === "world" ? "world" : "china";
}

function boundsForView(view: FlavorMapView) {
  return resolveView(view) === "world" ? WORLD_BOUNDS : CHINA_BOUNDS;
}

function projectUnclamped(
  latitude: number,
  longitude: number,
  view: FlavorMapView,
) {
  const bounds = boundsForView(view);
  const width = MAP_VIEWBOX.width - MAP_PADDING.left - MAP_PADDING.right;
  const height = MAP_VIEWBOX.height - MAP_PADDING.top - MAP_PADDING.bottom;
  return {
    x: MAP_PADDING.left + ((longitude - bounds.west) / (bounds.east - bounds.west)) * width,
    y: MAP_PADDING.top + ((bounds.north - latitude) / (bounds.north - bounds.south)) * height,
  };
}

export function isWithinChinaBounds(latitude: number, longitude: number): boolean {
  return (
    Number.isFinite(latitude) &&
    Number.isFinite(longitude) &&
    latitude >= CHINA_BOUNDS.south &&
    latitude <= CHINA_BOUNDS.north &&
    longitude >= CHINA_BOUNDS.west &&
    longitude <= CHINA_BOUNDS.east
  );
}

export function isWithinMapBounds(
  latitude: number,
  longitude: number,
  view: FlavorMapView,
): boolean {
  const bounds = boundsForView(view);
  return (
    Number.isFinite(latitude) &&
    Number.isFinite(longitude) &&
    latitude >= bounds.south &&
    latitude <= bounds.north &&
    longitude >= bounds.west &&
    longitude <= bounds.east
  );
}

export function projectToMap(
  latitude: number,
  longitude: number,
  view: FlavorMapView,
) {
  const point = projectUnclamped(latitude, longitude, view);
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

function svgNumber(value: number): string {
  return Number(value.toFixed(2)).toString();
}

function ringToPath(ring: LinearRing, view: FlavorMapView): string {
  const segments: Array<Array<{ x: number; y: number }>> = [[]];
  let previousLongitude: number | null = null;

  for (const coordinate of ring) {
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
      projectUnclamped(latitude, longitude, view),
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

export function geometryToSvgPath(
  geometry: CountryGeometry,
  view: FlavorMapView,
): string {
  if (geometry.type === "Polygon") {
    return geometry.coordinates
      .map((ring) => ringToPath(ring, view))
      .filter(Boolean)
      .join(" ");
  }
  return geometry.coordinates
    .flatMap((polygon) => polygon)
    .map((ring) => ringToPath(ring, view))
    .filter(Boolean)
    .join(" ");
}

export function isChinaFeature(feature: CountryFeature): boolean {
  const properties = feature.properties || {};
  return (
    properties.ISO_A2 === "CN" ||
    properties.ADMIN === "China" ||
    properties.NAME === "China"
  );
}

function compactRegionName(marker: MapMarkerLabelSource): string {
  if (marker.precision === "national") return "全国流传";
  const province = marker.province.trim();
  const city = marker.city.trim();
  const looksLikeCity =
    city !== province && /(?:市|自治州|地区|盟)$/.test(city);
  const preferred =
    city && (marker.precision === "city" || looksLikeCity)
      ? city
      : province || city;
  return preferred.replace(
    /(壮族自治区|回族自治区|维吾尔自治区|特别行政区|自治区|省|市)$/,
    "",
  );
}

export function formatMarkerLabel(
  marker: MapMarkerLabelSource,
  view: FlavorMapView,
  options: { includeCount?: boolean } = {},
): string {
  const localLabel = compactRegionName(marker);
  const inferredCountry =
    marker.latitude !== undefined && marker.longitude !== undefined
      ? isWithinChinaBounds(marker.latitude, marker.longitude)
        ? "中国"
        : ""
      : "";
  const country = (marker.country || inferredCountry).trim();
  const parts =
    view === "world" && country && country !== localLabel
      ? [country, localLabel]
      : [localLabel];
  const label = parts.join(" · ");
  return options.includeCount === false
    ? label
    : `${label} (${marker.dish_count})`;
}

export interface MapLabelBox {
  left: number;
  right: number;
  top: number;
  bottom: number;
}

function measureLabelWidth(text: string): number {
  let width = 0;
  for (const character of text) {
    width += character.codePointAt(0)! > 255 ? 12 : 6.4;
  }
  return width + 4;
}

export function getMapLabelBox(
  text: string,
  placement: MapLabelPlacement,
): MapLabelBox {
  const width = measureLabelWidth(text);
  const { x, y, textAnchor: anchor } = placement;
  const left = anchor === "start" ? x : anchor === "end" ? x - width : x - width / 2;
  return {
    left,
    right: left + width,
    top: y - 14,
    bottom: y + 5,
  };
}

function overlapArea(left: MapLabelBox, right: MapLabelBox, margin = 0): number {
  const width = Math.max(
    0,
    Math.min(left.right, right.right) -
      Math.max(left.left, right.left) +
      margin,
  );
  const height = Math.max(
    0,
    Math.min(left.bottom, right.bottom) -
      Math.max(left.top, right.top) +
      margin,
  );
  return width * height;
}

function outsideViewportArea(box: MapLabelBox): number {
  const horizontalOverflow =
    Math.max(0, 10 - box.left) +
    Math.max(0, box.right - (MAP_VIEWBOX.width - 10));
  const verticalOverflow =
    Math.max(0, 10 - box.top) +
    Math.max(0, box.bottom - (MAP_VIEWBOX.height - 10));
  return horizontalOverflow + verticalOverflow;
}

function labelCandidates(marker: MapLabelMarkerInput): MapLabelPlacement[] {
  const offsets: Array<{
    dx: number;
    dy: number;
    textAnchor: MapLabelPlacement["textAnchor"];
  }> = [
    { dx: 0, dy: -19, textAnchor: "middle" },
    { dx: 0, dy: 31, textAnchor: "middle" },
    { dx: 20, dy: 4, textAnchor: "start" },
    { dx: -20, dy: 4, textAnchor: "end" },
    { dx: 15, dy: -17, textAnchor: "start" },
    { dx: -15, dy: -17, textAnchor: "end" },
    { dx: 15, dy: 26, textAnchor: "start" },
    { dx: -15, dy: 26, textAnchor: "end" },
    { dx: 0, dy: -38, textAnchor: "middle" },
    { dx: 0, dy: 50, textAnchor: "middle" },
    { dx: 40, dy: 4, textAnchor: "start" },
    { dx: -40, dy: 4, textAnchor: "end" },
    { dx: 34, dy: -34, textAnchor: "start" },
    { dx: -34, dy: -34, textAnchor: "end" },
    { dx: 34, dy: 43, textAnchor: "start" },
    { dx: -34, dy: 43, textAnchor: "end" },
    { dx: 0, dy: -60, textAnchor: "middle" },
    { dx: 0, dy: 72, textAnchor: "middle" },
    { dx: 62, dy: 4, textAnchor: "start" },
    { dx: -62, dy: 4, textAnchor: "end" },
    { dx: 56, dy: -54, textAnchor: "start" },
    { dx: -56, dy: -54, textAnchor: "end" },
    { dx: 56, dy: 64, textAnchor: "start" },
    { dx: -56, dy: 64, textAnchor: "end" },
  ];
  return offsets.map(({ dx, dy, textAnchor }) => ({
    x: marker.x + dx,
    y: marker.y + dy,
    textAnchor,
  }));
}

export function placeMapLabels(
  markers: MapLabelMarkerInput[],
): Map<string, MapLabelPlacement> {
  const ordered = [...markers].sort(
    (left, right) =>
      Number(Boolean(right.priority)) - Number(Boolean(left.priority)) ||
      left.y - right.y ||
      left.x - right.x,
  );
  const markerBoxes = markers.map((marker) => ({
    id: marker.id,
    box: {
      left: marker.x - 14,
      right: marker.x + 14,
      top: marker.y - 14,
      bottom: marker.y + 14,
    },
  }));
  const occupiedLabels: MapLabelBox[] = [];
  const placements = new Map<string, MapLabelPlacement>();

  for (const marker of ordered) {
    const candidates = labelCandidates(marker);
    let selected = {
      placement: candidates[0],
      box: getMapLabelBox(marker.text, candidates[0]),
      score: Number.POSITIVE_INFINITY,
    };

    for (const placement of candidates) {
      const box = getMapLabelBox(marker.text, placement);
      const score =
        outsideViewportArea(box) * 100 +
        occupiedLabels.reduce(
          (total, occupied) => total + overlapArea(box, occupied, 3) * 10,
          0,
        ) +
        markerBoxes.reduce(
          (total, markerBox) =>
            markerBox.id === marker.id
              ? total
              : total + overlapArea(box, markerBox.box, 4) * 8,
          0,
        );
      if (score < selected.score) {
        selected = { placement, box, score };
      }
      if (score === 0) break;
    }

    placements.set(marker.id, selected.placement);
    occupiedLabels.push(selected.box);
  }

  return placements;
}
