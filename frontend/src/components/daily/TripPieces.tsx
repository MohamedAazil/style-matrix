import { capitalize, dayLabel, shortDate, weekdayShort } from "@/lib/daily/format";
import type { DailyWeather, TripStats } from "@/lib/daily/types";
import { cn } from "@/lib/utils";
import { CheckCircle2, Circle, Layers, Shirt, Sparkles } from "lucide-react";
import { OutfitStrip, type StripItem } from "./OutfitStrip";
import { DayWeather } from "./WeatherBits";

export function TripStatTiles({ stats }: { stats: TripStats }) {
  const tiles = [
    { label: "Pieces to pack", value: stats.items, icon: Shirt },
    { label: "Outfit combinations", value: stats.outfit_combinations, icon: Sparkles },
    { label: "Packed", value: `${stats.packed}/${stats.total}`, icon: CheckCircle2 },
  ];
  return (
    <div className="grid grid-cols-3 gap-2 sm:gap-3">
      {tiles.map(({ label, value, icon: Icon }) => (
        <div key={label} className="rounded-2xl border bg-card p-3 sm:p-4">
          <Icon className="size-4 text-brand mb-2" />
          <p className="text-xl sm:text-2xl font-bold tabular-nums">{value}</p>
          <p className="text-xs text-muted-foreground mt-0.5">{label}</p>
        </div>
      ))}
    </div>
  );
}

export function PackProgress({ packed, total, className }: { packed: number; total: number; className?: string }) {
  const percent = total > 0 ? Math.round((packed / total) * 100) : 0;
  return (
    <div className={className}>
      <div className="flex justify-between text-xs text-muted-foreground mb-1">
        <span>{packed} of {total} packed</span>
        <span className="tabular-nums">{percent}%</span>
      </div>
      <div
        className="h-2 rounded-full bg-muted overflow-hidden"
        role="progressbar"
        aria-label="Packing progress"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
      >
        <div
          className={cn("h-full rounded-full transition-[width] duration-300", percent === 100 ? "bg-emerald-500" : "bg-linear-to-r from-indigo-500 to-rose-500")}
          style={{ width: `${percent}%` }}
        />
      </div>
    </div>
  );
}

export interface DayPlanView {
  date: string;
  activity: string | null;
  weather: DailyWeather | null;
  items: StripItem[];
}

export function DayPlanList({ plans }: { plans: DayPlanView[] }) {
  if (plans.length === 0) {
    return <p className="text-sm text-muted-foreground">No day plans yet. Regenerate the trip to build them.</p>;
  }
  return (
    <ol className="space-y-2">
      {plans.map((plan, index) => (
        <li key={plan.date} className="flex gap-3 rounded-2xl border bg-card p-3">
          <div className="w-12 shrink-0 text-center">
            <p className="text-[11px] uppercase tracking-wide text-muted-foreground">Day {index + 1}</p>
            <p className="text-sm font-semibold">{weekdayShort(plan.date)}</p>
            <p className="text-[11px] text-muted-foreground">{shortDate(plan.date)}</p>
          </div>
          <div className="min-w-0 grow">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 mb-2">
              <span className="text-sm font-medium">{plan.activity ? capitalize(plan.activity) : dayLabel(plan.date)}</span>
              {plan.weather && <DayWeather weather={plan.weather} />}
            </div>
            {plan.items.length > 0 ? (
              <OutfitStrip items={plan.items} size="sm" />
            ) : (
              <p className="text-xs text-muted-foreground">Free day: mix anything from the capsule.</p>
            )}
          </div>
        </li>
      ))}
    </ol>
  );
}

export function ReadOnlyPacking({ items }: { items: { label: string; packed: boolean; image_url: string | null }[] }) {
  return (
    <ul className="divide-y rounded-2xl border bg-card">
      {items.map((item, index) => (
        <li key={`${item.label}-${index}`} className="flex items-center gap-3 px-3 py-2">
          {item.packed ? <CheckCircle2 className="size-4 text-success shrink-0" /> : <Circle className="size-4 text-muted-foreground shrink-0" />}
          {item.image_url ? (
            <img src={item.image_url} alt="" loading="lazy" className="size-9 rounded-md bg-tile object-contain shrink-0" />
          ) : (
            <span className="size-9 rounded-md bg-muted grid place-items-center shrink-0"><Layers className="size-4 text-muted-foreground" /></span>
          )}
          <span className={cn("text-sm", item.packed && "text-muted-foreground line-through")}>{item.label}</span>
        </li>
      ))}
    </ul>
  );
}

export function ActivityList({ activities }: { activities: string[] }) {
  if (activities.length === 0) return null;
  return (
    <span className="text-sm text-muted-foreground">{activities.map(capitalize).join(" · ")}</span>
  );
}
