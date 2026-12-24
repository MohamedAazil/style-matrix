// Shapes returned by /api/daily (see backend/app/routes/daily_routes.py)

export type Condition = "clear" | "cloudy" | "rain" | "snow";

export interface DailyOutfitItem {
  id: number;
  url: string;
  category: string;
  name: string | null;
  slot: string | null;
}

export interface DailyOutfit {
  score: number;
  items: DailyOutfitItem[];
}

export interface DailyWeatherNow {
  temperature: number | null;
  condition: Condition;
  location_name: string | null;
}

export interface DailyWeather {
  date: string;
  temp_max: number | null;
  temp_min: number | null;
  condition: Condition;
  precipitation_probability: number | null;
}

export interface DailySettings {
  notify_enabled: boolean;
  notify_time: string;
  timezone: string;
  location_name: string | null;
  latitude: number | null;
  longitude: number | null;
  push_subscriptions: number;
  push_mode: "demo" | "live";
  vapid_public_key: string | null;
  next_notification_at: string | null;
}

export interface TodayEvent {
  id: number;
  title: string;
  starts_at: string;
  all_day: boolean;
  occasion: string | null;
  dress_code: string | null;
}

export interface TodayResponse {
  date: string;
  greeting: string;
  headline: string;
  weather: DailyWeatherNow | null;
  events: TodayEvent[];
  laundry: { available: number; in_wash: number };
  prompt: string;
  outfits: DailyOutfit[];
  total_items: number;
}

export interface InboxNotification {
  id: number;
  kind: string;
  title: string;
  body: string | null;
  data: { url?: string; image_urls?: string[]; item_ids?: number[]; [key: string]: unknown } | null;
  channel: "push" | "in_app";
  push_status: string | null;
  created_at: string;
  read_at: string | null;
}

export interface InboxResponse {
  items: InboxNotification[];
  unread: number;
}

export type CalendarProvider = "google" | "outlook";

export interface CalendarConnection {
  provider: CalendarProvider;
  account_email: string | null;
  status: string;
  connected_at: string | null;
  last_synced_at: string | null;
  event_count: number;
}

export interface ConnectionsResponse {
  connections: CalendarConnection[];
  mode: "demo" | "live";
  providers: CalendarProvider[];
}

export type PlanStatus = "none" | "suggested" | "accepted";

export interface CalendarEvent {
  id: number;
  title: string;
  description: string | null;
  location: string | null;
  starts_at: string;
  ends_at: string | null;
  all_day: boolean;
  source: "manual" | CalendarProvider;
  occasion: string | null;
  dress_code: string | null;
  classified_by: "llm" | "rules" | "user" | null;
  plan_status: PlanStatus;
  planned_items: DailyOutfitItem[];
}

export interface PackingItem {
  id: number;
  item_id: number | null;
  label: string;
  packed: boolean;
  position: number;
  image_url: string | null;
  category: string | null;
}

export interface DayPlan {
  date: string;
  activity: string | null;
  weather: DailyWeather | null;
  items: DailyOutfitItem[];
}

export interface TripStats {
  items: number;
  outfit_combinations: number;
  packed: number;
  total: number;
}

export interface TripSummary {
  id: number;
  destination: string;
  start_date: string;
  end_date: string;
  days: number;
  activities: string[];
  packed: number;
  total: number;
  shared: boolean;
  cover_urls: string[];
}

export interface Trip {
  id: number;
  destination: string;
  country: string | null;
  latitude: number | null;
  longitude: number | null;
  start_date: string;
  end_date: string;
  days: number;
  activities: string[];
  forecast: DailyWeather[];
  capsule: DailyOutfitItem[];
  day_plans: DayPlan[];
  packing_items: PackingItem[];
  share_url: string | null;
  stats: TripStats;
  forecast_note: string | null;
}

// What a share link shows: no item ids, nothing private
export interface PublicTripItem {
  url: string;
  category: string;
  name: string | null;
  slot: string | null;
}

export interface PublicTrip {
  destination: string;
  country: string | null;
  start_date: string;
  end_date: string;
  days: number;
  activities: string[];
  forecast: DailyWeather[];
  day_plans: { date: string; activity: string | null; weather: DailyWeather | null; items: PublicTripItem[] }[];
  packing_items: { label: string; packed: boolean; image_url: string | null }[];
  stats: TripStats;
}

export const OCCASIONS = [
  "work", "interview", "formal", "wedding", "party", "date", "dinner", "sport", "outdoor", "travel", "casual",
] as const;

export const DRESS_CODES = ["casual", "smart casual", "business", "cocktail", "formal", "athletic"] as const;

export const TRIP_ACTIVITIES = [
  "sightseeing", "business", "beach", "hiking", "dinner", "wedding", "nightlife", "gym", "skiing",
] as const;

export const PROVIDER_NAMES: Record<CalendarProvider, string> = {
  google: "Google Calendar",
  outlook: "Outlook",
};
