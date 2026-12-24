// Response shapes for /api/moat and /api/public/moat (see backend/app/routes/moat_routes.py)
import type { WardrobeSlot } from "@/types";

export interface TasteCategory {
  category: string;
  name: string;
  slot: WardrobeSlot | null;
  affinity: number;
}

export interface TasteColor {
  color: string;
  affinity: number;
}

export interface TasteItem {
  id: number;
  url: string;
  name: string | null;
  category: string;
  score: number;
}

export interface TasteData {
  ready: boolean;
  min_signals: number;
  confidence: number;
  max_adjustment: number;
  signals: { likes: number; dislikes: number; saved_outfits: number; wears: number };
  positive_count: number;
  negative_count: number;
  personalization_enabled: boolean;
  top_categories: TasteCategory[];
  avoided_categories: TasteCategory[];
  top_colors: TasteColor[];
  avoided_colors: TasteColor[];
  loved_items: TasteItem[];
  avoided_items: TasteItem[];
  recent_impact: { runs: number; reordered_share: number; top_changed_share: number; average_adjustment: number };
  updated_at: string | null;
}

export interface SuggestedOutfit {
  score: number;
  outfit: Record<string, { id: number; url: string }>;
  base_score?: number;
  taste_adjustment?: number;
  previous_rank?: number;
}

export interface TasteCompare {
  ready: boolean;
  baseline: SuggestedOutfit[];
  personalized: SuggestedOutfit[];
  stats: { applied: boolean; outfits: number; moved: number; top_changed: boolean; average_adjustment: number; weight: number };
}

export interface ImpactItem {
  id: number;
  name: string;
  url: string;
  category: string;
  price: number | null;
  wears: number;
  cost_per_wear: number | null;
}

export interface ImpactMonth {
  month: string;
  wears: number;
  rewears: number;
  items_worn?: number;
  co2e_saved_kg: number;
  water_saved_l?: number;
}

export interface ImpactSlot {
  slot: WardrobeSlot;
  items: number;
  value: number;
  wears: number;
  rewears: number;
  co2e_saved_kg: number;
  water_saved_l: number;
}

export interface ImpactDashboard {
  estimate: boolean;
  methodology: string;
  sources: { name: string; url?: string }[];
  totals: {
    items: number;
    priced_items: number;
    sold_items: number;
    wardrobe_value: number;
    unworn_value: number;
    average_cost_per_wear: number | null;
    total_wears: number;
    rewears: number;
    utilisation_rate: number;
    ever_worn_rate: number;
    utilisation_window_days: number;
    co2e_saved_kg: number;
    water_saved_l: number;
  };
  equivalents: { km_not_driven: number; showers: number };
  monthly: ImpactMonth[];
  by_slot: ImpactSlot[];
  best_cost_per_wear: ImpactItem[];
  worst_cost_per_wear: ImpactItem[];
  unworn_items: ImpactItem[];
  factors: { typical_wears_per_garment: number; by_slot: Record<string, { co2e_kg: number; water_l: number }> };
  share: ImpactShare;
}

export interface ImpactShare {
  enabled: boolean;
  url: string | null;
}

export interface PublicImpact {
  estimate: boolean;
  methodology: string;
  totals: {
    items: number;
    total_wears: number;
    rewears: number;
    utilisation_rate: number;
    co2e_saved_kg: number;
    water_saved_l: number;
    sold_items: number;
  };
  equivalents: { km_not_driven: number; showers: number };
  monthly: ImpactMonth[];
}

export interface ApiKeySummary {
  id: number;
  name: string;
  prefix: string;
  rate_limit_per_minute: number;
  monthly_quota: number | null;
  usage_this_month: number;
  created_at: string | null;
  last_used_at: string | null;
  revoked_at: string | null;
  active: boolean;
}

export interface CreatedApiKey extends ApiKeySummary {
  key: string;
}

export interface Organization {
  id: number;
  name: string;
  created_at: string | null;
}

export interface DeveloperData {
  organization: Organization | null;
  keys: ApiKeySummary[];
  limits: { max_active_keys: number; max_rate_limit_per_minute: number };
  base_url: string;
}

export interface DeveloperUsage {
  days: number;
  total_requests: number;
  total_errors: number;
  daily: { date: string; requests: number; errors: number }[];
  endpoints: { endpoint: string; requests: number; errors: number; average_ms: number }[];
  by_key: { key_id: number; requests: number }[];
}
