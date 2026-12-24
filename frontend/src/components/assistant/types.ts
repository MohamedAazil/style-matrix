import type { WardrobeSlot } from "@/types";

export interface ChatItem {
  id: number;
  name: string;
  url: string | null;
  category: string;
  category_name: string;
  slot: WardrobeSlot | null;
  color: string | null;
  sold: boolean;
}

export interface ChatOutfit {
  kind: "suggestion" | "worn";
  item_ids: number[];
  score: number | null;
  outfit_key?: string;
}

export interface ChatMessage {
  id: number | string;
  role: "user" | "assistant";
  content: string;
  created_at: string | null;
  item_ids: number[];
  items: Record<string, ChatItem>;
  outfits: ChatOutfit[];
  tools: string[];
  provider?: string;
}

export interface ConversationSummary {
  id: number;
  title: string;
  created_at: string;
  updated_at: string;
  preview: string | null;
}

export interface ConversationDetail extends ConversationSummary {
  messages: ChatMessage[];
}

export interface ChatReply {
  conversation: ConversationSummary;
  message: ChatMessage;
}

export interface ImportCandidate {
  id: number;
  name: string;
  category: number | null;
  category_name: string | null;
  slot: WardrobeSlot | null;
  color: string | null;
  brand: string | null;
  price: number | null;
  currency: string | null;
  store: string | null;
  image_url: string | null;
  selected: boolean;
  created_item_id: number | null;
}

export interface ImportBatch {
  id: number;
  source: "email_text" | "screenshot" | "forward";
  store: string | null;
  status: "review" | "confirmed" | "discarded";
  extracted_by: "llm" | "rules" | null;
  created_at: string;
  demo: boolean;
  candidates: ImportCandidate[];
  selected_count: number;
}

export interface ConfirmResult {
  batch: ImportBatch;
  created: number;
  with_embedding: number;
  items: { id: number; name: string; category: string; url: string; has_embedding: boolean }[];
}

export const TOOL_NAMES: Record<string, string> = {
  search_wardrobe: "wardrobe",
  suggest_outfits: "outfits",
  log_wear: "wear log",
  get_weather: "weather",
  get_wear_stats: "wear stats",
};
