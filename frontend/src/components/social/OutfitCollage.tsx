import { itemLabel } from "@/lib/social/format";
import type { SocialItem } from "@/lib/social/types";
import { cn } from "@/lib/utils";

const columnsFor = (count: number) => {
  if (count <= 1) return "grid-cols-1";
  if (count === 2 || count === 4) return "grid-cols-2";
  return "grid-cols-3";
};

// Square image grid for an outfit. Labels are optional so public pages stay clean.
export default function OutfitCollage({ items, showLabels = false, className }: {
  items: SocialItem[];
  showLabels?: boolean;
  className?: string;
}) {
  return (
    <div className={cn("grid gap-1 p-1", columnsFor(items.length), className)}>
      {items.map((item, index) => (
        <div key={`${item.url}-${index}`} className="relative aspect-square overflow-hidden rounded-lg bg-tile">
          <img src={item.url} alt={itemLabel(item.category)} loading="lazy" className="h-full w-full object-contain" />
          {showLabels && (
            <span className="absolute bottom-1.5 left-1.5 rounded bg-black/70 px-1.5 py-0.5 text-[11px] text-white">
              {itemLabel(item.category)}
            </span>
          )}
        </div>
      ))}
    </div>
  );
}
