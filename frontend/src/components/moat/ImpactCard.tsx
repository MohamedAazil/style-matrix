import { Sparkline } from "@/components/moat/charts";
import { formatLitres, formatNumber, formatPercent, monthLabel } from "@/lib/moat/format";
import type { PublicImpact } from "@/lib/moat/types";
import { cn } from "@/lib/utils";
import { Droplets, Leaf, Repeat, Shirt } from "lucide-react";

// The shareable summary card, used both on the public page and as a preview
export function ImpactCard({ data, className }: { data: PublicImpact; className?: string }) {
  const { totals, equivalents, monthly } = data;
  const months = monthly.slice(-6);
  const first = months[0]?.month;
  const last = months[months.length - 1]?.month;
  const stats = [
    { icon: Leaf, label: "CO₂e saved", value: `${formatNumber(totals.co2e_saved_kg, 1)} kg`, tone: "text-success" },
    { icon: Droplets, label: "Water saved", value: formatLitres(totals.water_saved_l), tone: "text-info" },
    { icon: Repeat, label: "Rewears", value: formatNumber(totals.rewears), tone: "text-brand" },
    { icon: Shirt, label: "Wardrobe in use", value: formatPercent(totals.utilisation_rate), tone: "text-highlight" },
  ];
  return (
    <article
      aria-label="Wardrobe impact summary"
      className={cn(
        "relative overflow-hidden rounded-3xl border border-emerald-500/20 hero-surface-impact p-6 shadow-2xl",
        className,
      )}
    >
      <div className="pointer-events-none absolute -right-16 -top-16 size-48 rounded-full bg-emerald-500/10 blur-3xl" />
      <div className="relative flex items-center gap-2 text-sm font-medium text-success">
        <Leaf className="size-4" aria-hidden="true" />
        Rewearing, not rebuying
      </div>
      <p className="relative mt-3 text-3xl font-bold tracking-tight md:text-4xl">
        {formatNumber(totals.co2e_saved_kg, 1)} kg CO₂e
        <span className="block text-base font-medium text-muted-foreground md:text-lg">
          saved by wearing {formatNumber(totals.items)} pieces {formatNumber(totals.total_wears)} times
        </span>
      </p>
      <dl className="relative mt-6 grid grid-cols-2 gap-3 sm:grid-cols-4">
        {stats.map(({ icon: Icon, label, value, tone }) => (
          <div key={label} className="rounded-2xl bg-background/40 p-3 backdrop-blur">
            <dt className="flex items-center gap-1.5 text-xs text-muted-foreground">
              <Icon className={cn("size-3.5", tone)} aria-hidden="true" />
              {label}
            </dt>
            <dd className="mt-1 text-lg font-semibold tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
      {months.length > 1 && (
        <div className="relative mt-5">
          <Sparkline values={months.map((month) => month.co2e_saved_kg)} ariaLabel="CO2e saved per month, last six months" />
          <div className="flex justify-between text-[11px] text-muted-foreground">
            <span>{first && monthLabel(first, true)}</span>
            <span>{last && monthLabel(last, true)}</span>
          </div>
        </div>
      )}
      <p className="relative mt-4 text-xs text-muted-foreground">
        That's like {formatNumber(equivalents.km_not_driven)} km not driven and {formatNumber(equivalents.showers)} showers' worth of water.
        Estimates, based on average footprints for making new clothes.
      </p>
    </article>
  );
}
