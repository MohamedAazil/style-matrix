import { getCategoryName } from "@/lib/categories";
import { slotOf } from "@/lib/vision/slots";
import { cn } from "@/lib/utils";
import type { WardrobeSlot } from "@/types";
import { motion } from "framer-motion";
import { Layers } from "lucide-react";

export interface BoardItem {
  id: number;
  url: string;
  category: string;
  name?: string | null;
}

interface Placement {
  left: number;
  top: number;
  width: number;
  height: number;
  rotate: number;
  z: number;
}

// Where each piece lies on the flat-lay, in percent of the board
const PLACEMENTS: Record<WardrobeSlot, Placement> = {
  outer: { left: 3, top: 5, width: 42, height: 46, rotate: -5, z: 1 },
  top: { left: 30, top: 4, width: 42, height: 40, rotate: 2, z: 2 },
  full: { left: 24, top: 5, width: 52, height: 70, rotate: 0, z: 2 },
  bottom: { left: 29, top: 42, width: 42, height: 48, rotate: -1, z: 1 },
  shoes: { left: 66, top: 70, width: 30, height: 25, rotate: 8, z: 3 },
  accessory: { left: 68, top: 7, width: 27, height: 24, rotate: 10, z: 3 },
};

function placementsFor(items: BoardItem[]) {
  const bySlot = new Map<WardrobeSlot, BoardItem>();
  const extras: BoardItem[] = [];
  for (const item of items) {
    const slot = slotOf(item.category) ?? "accessory";
    if (bySlot.has(slot)) extras.push(item);
    else bySlot.set(slot, item);
  }
  return {
    extras,
    placed: [...bySlot.entries()].map(([slot, item]) => {
      let placement = PLACEMENTS[slot];
      // A lone layer takes the top's spot
      if (slot === "outer" && !bySlot.has("top") && !bySlot.has("full")) placement = PLACEMENTS.top;
      return { item, slot, placement };
    }),
  };
}

/** A flat-lay of the outfit's pieces, drawn in the browser. Used while
 * rendered try-ons are unavailable, and as a thumbnail in the gallery. */
export default function OutfitBoard({
  items,
  personUrl,
  label = "Outfit board preview",
  compact = false,
  className,
}: {
  items: BoardItem[];
  personUrl?: string | null;
  label?: string | null;
  compact?: boolean;
  className?: string;
}) {
  const { placed, extras } = placementsFor(items);

  return (
    <div
      role="img"
      aria-label={`${label ?? "Outfit"}: ${items.map((item) => item.name || getCategoryName(item.category)).join(", ")}`}
      className={cn(
        "relative aspect-[3/4] w-full overflow-hidden rounded-2xl bg-[#f3efe8] shadow-inner",
        "bg-[radial-gradient(circle_at_30%_20%,#fbf9f5_0%,#f3efe8_45%,#e9e3d9_100%)]",
        className
      )}
    >
      {/* Faint paper grain */}
      <div className="pointer-events-none absolute inset-0 opacity-[0.07] bg-[repeating-linear-gradient(45deg,#000_0_1px,transparent_1px_6px)]" />

      {placed.map(({ item, slot, placement }, index) => (
        <motion.img
          key={`${slot}-${item.id}`}
          src={item.url}
          alt=""
          loading="lazy"
          initial={{ opacity: 0, scale: 0.92, rotate: placement.rotate - 4 }}
          animate={{ opacity: 1, scale: 1, rotate: placement.rotate }}
          transition={{ delay: compact ? 0 : index * 0.07, type: "spring", stiffness: 220, damping: 22 }}
          className="absolute object-contain mix-blend-multiply"
          style={{
            left: `${placement.left}%`,
            top: `${placement.top}%`,
            width: `${placement.width}%`,
            height: `${placement.height}%`,
            zIndex: placement.z,
          }}
        />
      ))}

      {extras.length > 0 && !compact && (
        <div className="absolute bottom-3 left-3 z-10 flex gap-1.5">
          {extras.slice(0, 3).map((item) => (
            <img loading="lazy" decoding="async" key={item.id} src={item.url} alt="" className="size-10 rounded-lg bg-white/80 object-contain p-0.5 mix-blend-multiply" />
          ))}
        </div>
      )}

      {personUrl && !compact && (
        <img
          src={personUrl}
          alt="Your photo"
          className="absolute bottom-3 left-3 z-10 h-20 w-14 rounded-lg border-2 border-white object-cover shadow-lg"
          style={extras.length > 0 ? { left: "auto", right: "0.75rem", bottom: "auto", top: "0.75rem" } : undefined}
        />
      )}

      {label && (
        <span
          className={cn(
            "absolute z-10 inline-flex items-center gap-1 rounded-full bg-zinc-900/80 font-medium text-white backdrop-blur",
            compact ? "left-2 top-2 px-1.5 py-0.5 text-[10px]" : "left-3 top-3 px-2.5 py-1 text-xs"
          )}
        >
          <Layers className={compact ? "size-2.5" : "size-3"} />
          {label}
        </span>
      )}

      {items.length === 0 && (
        <div className="absolute inset-0 flex items-center justify-center p-6 text-center text-sm text-zinc-500">
          Pick some pieces to lay out the outfit
        </div>
      )}
    </div>
  );
}
