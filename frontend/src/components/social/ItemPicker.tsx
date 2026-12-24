import { Button } from "@/components/ui/button";
import { useApi } from "@/hooks/useApi";
import { errorMessage } from "@/lib/apiError";
import { itemLabel } from "@/lib/social/format";
import type { ClothingItem, ItemsResponse } from "@/types";
import { Check } from "lucide-react";
import { useEffect, useState } from "react";

// Grid of the user's clothes with multi-select. Loads up to 100 items.
export default function ItemPicker({ selected, onChange, max }: {
  selected: number[];
  onChange: (ids: number[]) => void;
  max?: number;
}) {
  const { apiJson, isReady } = useApi();
  const [items, setItems] = useState<ClothingItem[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!isReady) return;
    apiJson<ItemsResponse>("/wardrobe/items?limit=100")
      .then((data) => setItems(data.results))
      .catch((err) => setError(errorMessage(err, "Couldn't load your wardrobe.")));
  }, [apiJson, isReady]);

  const toggle = (id: number) => {
    if (selected.includes(id)) onChange(selected.filter((value) => value !== id));
    else if (!max || selected.length < max) onChange([...selected, id]);
  };

  if (error) return <p className="text-sm text-destructive">{error}</p>;
  if (!items) {
    return (
      <div aria-busy="true" className="grid grid-cols-4 sm:grid-cols-6 gap-2">
        {Array.from({ length: 12 }, (_, index) => <div key={index} className="aspect-square rounded-lg skeleton" />)}
      </div>
    );
  }
  if (items.length === 0) return <p className="text-sm text-muted-foreground">Add some clothes to your wardrobe first.</p>;

  return (
    <div>
      <div className="mb-2 flex items-center justify-between text-xs text-muted-foreground">
        <span>{selected.length} selected{max ? ` of ${max}` : ""}</span>
        {selected.length > 0 && <Button type="button" size="xs" variant="ghost" onClick={() => onChange([])}>Clear</Button>}
      </div>
      <div className="grid grid-cols-4 sm:grid-cols-6 gap-2 max-h-80 overflow-y-auto pr-1">
        {items.map((item) => {
          const active = selected.includes(item.id);
          return (
            <button
              key={item.id}
              type="button"
              aria-pressed={active}
              aria-label={`${item.name || itemLabel(item.category)}${active ? " (selected)" : ""}`}
              onClick={() => toggle(item.id)}
              className={`relative aspect-square overflow-hidden rounded-lg bg-tile ring-2 transition ${active ? "ring-indigo-400" : "ring-transparent hover:ring-border"}`}
            >
              <img src={item.image_url} alt="" loading="lazy" className="h-full w-full object-contain" />
              {active && (
                <span className="absolute right-1 top-1 grid size-5 place-items-center rounded-full bg-indigo-500 text-white">
                  <Check className="size-3" />
                </span>
              )}
            </button>
          );
        })}
      </div>
    </div>
  );
}
