import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/page-states";
import { useApi } from "@/hooks/useApi";
import { getCategoryName, SLOT_LABELS, WARDROBE_SLOTS } from "@/lib/categories";
import { errorMessage } from "@/lib/apiError";
import { cn } from "@/lib/utils";
import type { PickerItem } from "@/lib/vision/types";
import type { WardrobeSlot } from "@/types";
import { Check, Shirt } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

/** Multi-select grid of the user's wardrobe, filterable by slot. */
export default function WardrobePicker({
  selected,
  onToggle,
  slots = WARDROBE_SLOTS,
  onItemsLoaded,
  className,
}: {
  selected: number[];
  onToggle: (item: PickerItem) => void;
  slots?: WardrobeSlot[];
  onItemsLoaded?: (items: PickerItem[]) => void;
  className?: string;
}) {
  const { apiJson, isReady } = useApi();
  const [slot, setSlot] = useState<WardrobeSlot | "all">("all");
  const [items, setItems] = useState<PickerItem[] | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!isReady) return;
    let current = true;
    setItems(null);
    setError("");
    const params = new URLSearchParams({ limit: "100" });
    if (slot !== "all") params.set("slot", slot);
    apiJson<{ results: PickerItem[] }>(`/wardrobe/items?${params}`)
      .then((data) => {
        if (!current) return;
        setItems(data.results);
        onItemsLoaded?.(data.results);
      })
      .catch((err) => current && setError(errorMessage(err, "Couldn't load your wardrobe.")));
    return () => {
      current = false;
    };
    // onItemsLoaded is a notification only; refetching for it would loop
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [apiJson, isReady, slot, attempt]);

  return (
    <div className={className}>
      <div role="tablist" aria-label="Filter by type" className="-mx-1 mb-3 flex gap-1.5 overflow-x-auto px-1 pb-1">
        {(["all", ...slots] as const).map((value) => (
          <button
            key={value}
            role="tab"
            aria-selected={slot === value}
            onClick={() => setSlot(value)}
            className={cn(
              "shrink-0 rounded-full border px-3 py-1 text-xs font-medium transition-colors",
              slot === value ? "border-indigo-400 bg-indigo-500/15 text-brand-soft" : "text-muted-foreground hover:text-foreground"
            )}
          >
            {value === "all" ? "All" : SLOT_LABELS[value]}
          </button>
        ))}
      </div>

      {error && (
        <div className="rounded-xl border border-destructive/40 p-4 text-sm">
          {error}
          <Button variant="outline" size="sm" className="ml-3" onClick={() => setAttempt((n) => n + 1)}>Retry</Button>
        </div>
      )}

      {!error && items === null && (
        <div aria-busy="true" aria-label="Loading" className="grid grid-cols-3 gap-2 sm:grid-cols-4 md:grid-cols-5">
          {Array.from({ length: 10 }, (_, index) => (
            <div key={index} className="aspect-square skeleton rounded-xl" />
          ))}
        </div>
      )}

      {items?.length === 0 && (
        <EmptyState icon={Shirt} title="Nothing here yet" description="Add clothes to your wardrobe to pick them here.">
          <Button asChild size="sm"><Link to="/upload">Add clothes</Link></Button>
        </EmptyState>
      )}

      {items && items.length > 0 && (
        <div className="grid grid-cols-3 gap-2 sm:grid-cols-4 md:grid-cols-5">
          {items.map((item) => {
            const isSelected = selected.includes(item.id);
            const label = item.name || getCategoryName(item.category);
            return (
              <button
                key={item.id}
                type="button"
                aria-pressed={isSelected}
                aria-label={label}
                onClick={() => onToggle(item)}
                className={cn(
                  "group relative aspect-square overflow-hidden rounded-xl border-2 bg-tile transition-all",
                  isSelected ? "border-indigo-400 ring-2 ring-indigo-400/30" : "border-transparent hover:border-border"
                )}
              >
                <img src={item.image_url} alt="" loading="lazy" className="h-full w-full object-contain" />
                <span className="absolute inset-x-0 bottom-0 truncate bg-linear-to-t from-black/70 to-transparent px-1.5 pb-1 pt-4 text-left text-[11px] text-white">
                  {label}
                </span>
                {item.in_wash && (
                  <span className="absolute left-1 top-1 rounded bg-sky-500/90 px-1 text-[10px] font-medium text-white">In wash</span>
                )}
                {isSelected && (
                  <span className="absolute right-1 top-1 flex size-5 items-center justify-center rounded-full bg-indigo-500 text-white">
                    <Check className="size-3" />
                  </span>
                )}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
