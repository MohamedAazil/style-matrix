// Response shapes for /api/social and /api/public/social

export interface SocialItem {
  id?: number | null;
  url: string;
  category: string;
}

// --- Polls ---
export type PollStatus = "open" | "closed" | "expired";

export interface PollOptionOwner {
  position: number;
  label: string | null;
  item_ids: number[];
  items: SocialItem[];
  votes: number;
  percent: number;
}

export interface PollOwner {
  id: number;
  question: string;
  status: PollStatus;
  expires_at: string;
  created_at: string;
  share_url: string;
  total_votes: number;
  leader: number | null;
  options: PollOptionOwner[];
  comments?: { position: number | null; comment: string; created_at: string }[];
}

export interface PollResultRow {
  position: number;
  votes: number;
  percent: number;
}

export interface PollPublic {
  question: string;
  status: PollStatus;
  expires_at: string;
  options: { position: number; label: string | null; items: SocialItem[] }[];
  my_vote: number | null;
  results: PollResultRow[] | null;
  total_votes: number | null;
}

// --- Lookbook and twins ---
export interface PublicProfileSettings {
  exists: boolean;
  handle: string | null;
  display_name: string | null;
  bio: string | null;
  avatar_url: string | null;
  is_public: boolean;
  show_in_twins: boolean;
  public_url: string | null;
  wardrobe_size: number;
  min_items_for_twins: number;
}

export interface LookbookEntry {
  id: number;
  saved_outfit_id: number;
  name: string;
  caption: string | null;
  position: number;
  items: SocialItem[];
}

export interface StyleTwin {
  handle: string;
  display_name: string | null;
  avatar_url: string | null;
  match: number;
  preview: SocialItem[];
  url: string;
}

export interface TwinsResponse {
  results: StyleTwin[];
  wardrobe_size: number;
  min_items_for_twins: number;
}

export interface TwinPost {
  handle: string;
  display_name: string | null;
  match: number;
  name: string;
  caption: string | null;
  created_at: string | null;
  items: SocialItem[];
}

export interface PublicLookbook {
  handle: string;
  display_name: string | null;
  bio: string | null;
  avatar_url: string | null;
  entries: { name: string; caption: string | null; items: SocialItem[] }[];
}

// --- Stylists ---
export interface StylistProfile {
  id: number;
  name: string;
  headline: string | null;
  bio: string | null;
  avatar_url: string | null;
  specialties: string[];
  price_cents: number;
  platform_fee_cents: number;
  stylist_payout_cents: number;
  currency: string;
  rating: number | null;
  review_count: number;
  is_demo: boolean;
  active: boolean;
}

export type StylistRequestStatus = "pending_payment" | "paid" | "in_review" | "completed" | "canceled";

export interface StylistItem extends SocialItem {
  id: number;
  name?: string | null;
  color?: string | null;
  brand?: string | null;
}

export interface StylistRequest {
  id: number;
  status: StylistRequestStatus;
  goals: string | null;
  price_cents: number;
  platform_fee_cents: number;
  stylist_payout_cents: number;
  currency: string;
  payment_reference: string | null;
  notes: string | null;
  recommended_outfits: { name: string; items: StylistItem[] }[];
  items: StylistItem[];
  item_count: number;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
  stylist?: StylistProfile;
  client_label?: string;
}

export interface SavedOutfitSummary {
  id: number;
  name: string;
  created_at: string;
  items: SocialItem[];
}
