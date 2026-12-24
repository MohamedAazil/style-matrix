import type { WardrobeSlot } from "@/types";

// Matches SLOT_CATEGORIES in backend/app/outfit_rules.py
const SLOT_OF_CATEGORY: Record<number, WardrobeSlot> = {};
const SLOTS: Record<WardrobeSlot, number[]> = {
  top: [2, 4, 6, 7, 8, 9, 11, 15, 16, 17, 18, 19],
  outer: [0, 1, 3, 5, 10, 12, 13, 14, 37, 38],
  bottom: Array.from({ length: 16 }, (_, index) => 20 + index),
  full: [36, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49],
  shoes: [50],
  accessory: [51],
};
for (const [slot, categories] of Object.entries(SLOTS) as [WardrobeSlot, number[]][]) {
  for (const category of categories) SLOT_OF_CATEGORY[category] = slot;
}

export const slotOf = (category: string): WardrobeSlot | null => SLOT_OF_CATEGORY[Number(category)] ?? null;

// Pieces the try-on model can render
export const isRenderable = (category: string) => {
  const slot = slotOf(category);
  return slot === "top" || slot === "outer" || slot === "bottom" || slot === "full";
};
