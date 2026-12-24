// Shapes returned by /api/vision (backend/app/routes/vision_routes.py)

export interface BodyPhoto {
  id: number;
  image_url: string;
  is_default: boolean;
  created_at: string;
}

export type TryOnStatus = "queued" | "processing" | "succeeded" | "failed" | "not_configured";

export interface TryOnItem {
  id: number;
  url: string;
  category: string;
  name: string | null;
  rendered: boolean;
}

export interface TryOnJob {
  id: number;
  status: TryOnStatus;
  preview: boolean;
  result_url: string | null;
  error: string | null;
  provider: string | null;
  person_image_url: string;
  body_photo_id: number | null;
  saved_outfit_id: number | null;
  item_ids: number[];
  items: TryOnItem[];
  created_at: string;
  updated_at: string;
}

export interface TryOnStatusResponse {
  configured: boolean;
  mode: "live" | "not_configured";
  usage: { plan: string; limit: number | null; used: number };
  has_body_photo: boolean;
}

export interface SelfieCandidate {
  item_id: number;
  name: string | null;
  url: string;
  category: string;
  confidence: number;
}

export interface SelfieRegion {
  region: "upper" | "lower" | "full" | "shoes";
  label: string;
  candidates: SelfieCandidate[];
}

export interface SelfieLog {
  id: number;
  status: "pending" | "confirmed" | "discarded";
  image_url: string | null;
  regions: SelfieRegion[];
  suggested_item_ids: number[];
  confirmed_item_ids: number[];
  confirmed_items: { id: number; url: string; category: string }[];
  outfit_key: string | null;
  created_at: string;
}

// Subset of GET /api/wardrobe/items results used by the pickers
export interface PickerItem {
  id: number;
  name: string | null;
  image_url: string;
  category: string;
  in_wash: boolean;
}

export const isActiveJob = (job: TryOnJob) => job.status === "queued" || job.status === "processing";
