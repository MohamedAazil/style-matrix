import { getCategoryName } from "@/lib/categories";
import { cn } from "@/lib/utils";

export interface StripItem {
  id?: number;
  url: string;
  category: string;
  name: string | null;
}

const itemLabel = (item: StripItem) => item.name || getCategoryName(item.category);

// A row of item thumbnails; wraps on small screens
export function OutfitStrip({ items, size = "md", className }: {
  items: StripItem[];
  size?: "sm" | "md" | "lg";
  className?: string;
}) {
  const tile = { sm: "size-11", md: "size-16", lg: "size-20 sm:size-24" }[size];
  return (
    <ul className={cn("flex flex-wrap gap-1.5", className)} aria-label="Outfit pieces">
      {items.map((item, index) => (
        <li key={item.id ?? `${item.url}-${index}`} title={itemLabel(item)}>
          <img
            src={item.url}
            alt={itemLabel(item)}
            loading="lazy"
            className={cn(tile, "rounded-lg bg-tile object-contain")}
          />
        </li>
      ))}
    </ul>
  );
}

// Large hero layout: the first piece big, the rest stacked beside it
export function OutfitHero({ items }: { items: StripItem[] }) {
  if (items.length === 0) return null;
  const columns = items.length === 1 ? "grid-cols-1" : items.length <= 4 ? "grid-cols-2" : "grid-cols-3";
  return (
    <div className={cn("grid gap-1.5", columns)}>
      {items.map((item, index) => (
        <div
          key={item.id ?? `${item.url}-${index}`}
          className={cn(
            "relative overflow-hidden rounded-xl bg-tile",
            index === 0 && items.length === 3 ? "row-span-2 aspect-[1/2]" : "aspect-square",
          )}
        >
          <img src={item.url} alt={itemLabel(item)} loading="lazy" className="size-full object-contain" />
          <span className="absolute bottom-1.5 left-1.5 max-w-[calc(100%-0.75rem)] truncate rounded bg-black/70 px-1.5 py-0.5 text-[11px] text-white">
            {itemLabel(item)}
          </span>
        </div>
      ))}
    </div>
  );
}
