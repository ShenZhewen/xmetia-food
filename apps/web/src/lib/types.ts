export interface LocationInfo {
  province: string;
  city: string;
  latitude: number | null;
  longitude: number | null;
  precision: "city" | "province" | "national" | "pending";
  note: string;
}

export interface IngredientItem {
  name: string;
  normalized_name: string;
  amount: string;
  quantity: number | null;
  unit: string | null;
  section: "main" | "seasoning" | "garnish";
  note: string | null;
}

export interface StepItem {
  position: number;
  instruction: string;
  duration_seconds: number | null;
  temperature_c: number | null;
  heat_level: "low" | "medium" | "high" | null;
  safety_note: string | null;
  media_url: string | null;
}

export interface VariantSummary {
  id: string;
  slug: string;
  variant_key: string;
  variant_name: string;
  published_rank: number | null;
  time_minutes: number;
  difficulty: string;
}

export interface RecipeCard {
  id: string;
  dish_id: string;
  slug: string;
  dish_slug: string;
  dish_name: string;
  name: string;
  summary: string;
  cuisine: string;
  difficulty: string;
  time_minutes: number;
  servings: number;
  icon: string;
  variant_key: string;
  variant_name: string;
  published_rank: number | null;
  review_score: number;
  tags: string[];
  aliases: string[];
  cover_url: string | null;
  location: LocationInfo | null;
}

export interface RecipeDetail extends RecipeCard {
  ingredients: IngredientItem[];
  seasonings: IngredientItem[];
  steps: StepItem[];
  tips: string[];
  variants: VariantSummary[];
  source_code: string | null;
  reference_url: string | null;
  is_favorited: boolean;
  rating_avg: number | null;
  rating_count: number;
  updated_at: string;
}

export interface Paginated<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  has_more: boolean;
}

export interface StatsOverview {
  dish_count: number;
  recipe_count: number;
  cuisine_count: number;
  ingredient_count: number;
  game_level_count: number;
  mapped_dish_count: number;
  tags: { name: string; count: number }[];
}

export interface MapDishItem {
  dish_id: string;
  dish_slug: string;
  name: string;
  cuisine: string;
  summary: string;
  primary_recipe_slug: string;
  icon: string;
  time_minutes: number;
  variant_count: number;
}

export interface MapRegionMarker {
  id: string;
  country?: string;
  country_code?: string;
  province: string;
  city: string;
  latitude: number;
  longitude: number;
  precision: "city" | "province" | "national";
  note: string;
  dish_count: number;
  dishes: MapDishItem[];
}

export interface MapRegionsResponse {
  markers: MapRegionMarker[];
  total_mapped_dishes: number;
}

export interface MapRegionAggregate {
  name: string;
  dish_count: number;
  city_count: number;
  top_cuisines: string[];
  sample_dishes: string[];
  latitude: number | null;
  longitude: number | null;
}

export interface MapCityBubble {
  id: string;
  country: string;
  province: string;
  city: string;
  latitude: number;
  longitude: number;
  dish_count: number;
  top_cuisines: string[];
  cultural_tags: string[];
  sample_dishes: string[];
}

export interface MapOverviewResponse {
  scope: "all" | "china" | "world";
  total_dishes: number;
  total_regions: number;
  total_cities: number;
  regions: MapRegionAggregate[];
  cities: MapCityBubble[];
  available_cuisines: string[];
}

export interface MapDishCardOut {
  dish_id: string;
  dish_slug: string;
  name: string;
  cuisine: string;
  summary: string;
  primary_recipe_slug: string;
  cover_url: string | null;
  icon: string;
  time_minutes: number;
  difficulty: string;
  review_score: number;
  variant_count: number;
  country: string;
  province: string;
  city: string;
  cultural_region: string;
  geo_note: string;
}

export interface MapDishesResponse {
  items: MapDishCardOut[];
  total: number;
  page: number;
  page_size: number;
  region_title: string;
  region_subtitle: string;
  top_cuisines: string[];
}

export interface UserProfile {
  id: string;
  email: string;
  phone?: string | null;
  display_name: string;
  role: "user" | "editor" | "admin";
  status: string;
  created_at: string;
}

export interface GameStage {
  id: string;
  name: string;
  points: number;
  improvement: string;
  tasks: GameTask[];
}

export interface GameTask {
  id: string;
  kind: "choice" | "sort" | "hold" | "timing" | string;
  prompt: string;
  explanation: string;
  options?: { id: string; label: string; amount?: string; icon?: string }[];
  correct_option?: string;
  items?: { id: string; label: string; icon?: string }[];
  correct_order?: string[];
  hold_label?: string;
  duration_ms?: number;
  action_label?: string;
  perfect_ms?: number;
}

export interface GameLevel {
  id: string;
  level_key: string;
  recipe_id: string;
  recipe_slug: string;
  level_version: number;
  title: string;
  subtitle: string;
  difficulty: string;
  estimated_seconds: number;
  sort_order: number;
  config: { stages: GameStage[] };
  reviewed_by: string | null;
  review_notes: string;
  user_best_score: number | null;
  user_best_stars: number | null;
}

export interface LeaderboardEntry {
  rank: number;
  display_name: string;
  best_score: number;
  best_stars: number;
  best_elapsed_ms: number;
  attempts: number;
  updated_at: string;
}
