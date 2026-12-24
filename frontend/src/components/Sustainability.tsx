import { TrendChart, RingMeter, ShareBar } from "@/components/moat/charts";
import { ImpactCard } from "@/components/moat/ImpactCard";
import { CopyButton, ItemThumb, Section, SkeletonBlocks, StatTile } from "@/components/moat/shared";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { EmptyState, PageHeader } from "@/components/ui/page-states";
import { useToast } from "@/context/ToastContext";
import { useApi } from "@/hooks/useApi";
import { errorMessage } from "@/lib/apiError";
import { SLOT_LABELS } from "@/lib/categories";
import { isFeatureEnabled, useFeatures } from "@/lib/features";
import { CHART_COLORS, formatLitres, formatMoney, formatNumber, formatPercent, monthLabel } from "@/lib/moat/format";
import type { ImpactDashboard, ImpactItem, ImpactShare, PublicImpact } from "@/lib/moat/types";
import { useResource } from "@/lib/moat/useResource";
import { cn } from "@/lib/utils";
import {
  BadgeDollarSign, ChevronDown, Droplets, ExternalLink, Info, Leaf, Link2, Link2Off, Repeat, Share2, Shirt, Wallet,
} from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

function ItemRow({ title, items, empty, detail }: {
  title: string;
  items: ImpactItem[];
  empty: string;
  detail: (item: ImpactItem) => string;
}) {
  return (
    <Section title={title}>
      {items.length === 0 ? (
        <p className="text-sm text-muted-foreground">{empty}</p>
      ) : (
        <div className="grid grid-cols-3 gap-3 sm:grid-cols-5">
          {items.map((item) => (
            <ItemThumb key={item.id} url={item.url} name={item.name} category={item.category} detail={detail(item)} />
          ))}
        </div>
      )}
    </Section>
  );
}

function toPublic(data: ImpactDashboard): PublicImpact {
  return {
    estimate: true,
    methodology: data.methodology,
    totals: {
      items: data.totals.items,
      total_wears: data.totals.total_wears,
      rewears: data.totals.rewears,
      utilisation_rate: data.totals.utilisation_rate,
      co2e_saved_kg: data.totals.co2e_saved_kg,
      water_saved_l: data.totals.water_saved_l,
      sold_items: data.totals.sold_items,
    },
    equivalents: data.equivalents,
    monthly: data.monthly,
  };
}

function ShareSection({ data, onChange }: { data: ImpactDashboard; onChange: (share: ImpactShare) => void }) {
  const { apiJson } = useApi();
  const { showToast } = useToast();
  const [busy, setBusy] = useState(false);
  const [confirmOff, setConfirmOff] = useState(false);
  const share = data.share;

  const create = async () => {
    setBusy(true);
    try {
      const result = await apiJson<ImpactShare>("/moat/impact/share", "POST");
      onChange(result);
      showToast("Share link ready");
    } catch (error) {
      showToast(errorMessage(error, "Couldn't create the link."), { isError: true });
    } finally {
      setBusy(false);
    }
  };

  const turnOff = async () => {
    setBusy(true);
    const previous = share;
    onChange({ enabled: false, url: null });
    try {
      await apiJson<ImpactShare>("/moat/impact/share", "DELETE");
      showToast("Share link turned off. The old link no longer works.");
      setConfirmOff(false);
    } catch (error) {
      onChange(previous);
      showToast(errorMessage(error, "Couldn't turn the link off."), { isError: true });
    } finally {
      setBusy(false);
    }
  };

  const nativeShare = async () => {
    if (!share.url) return;
    try {
      await navigator.share({ title: "My wardrobe impact", text: `I've saved ${data.totals.co2e_saved_kg} kg CO2e by rewearing my clothes.`, url: share.url });
    } catch {
      // Cancelled by the user
    }
  };

  return (
    <Section
      title="Share your impact"
      description="A public card with your totals and trend only. No photos, item names or prices."
      action={share.enabled ? <Badge variant="success">Link on</Badge> : <Badge variant="outline">Private</Badge>}
    >
      <div className="grid gap-5 lg:grid-cols-[1fr_minmax(0,22rem)] lg:items-start">
        <ImpactCard data={toPublic(data)} />
        <div className="space-y-3">
          {share.enabled && share.url ? (
            <>
              <label className="block text-xs font-medium text-muted-foreground" htmlFor="impact-share-url">Public link</label>
              <div className="flex gap-2">
                <input
                  id="impact-share-url"
                  readOnly
                  value={share.url}
                  onFocus={(event) => event.currentTarget.select()}
                  className="h-9 min-w-0 flex-1 rounded-md border border-input bg-background/40 px-3 text-sm"
                />
                <CopyButton value={share.url} />
              </div>
              <div className="flex flex-wrap gap-2">
                <Button asChild variant="secondary" size="sm">
                  <a href={share.url} target="_blank" rel="noreferrer"><ExternalLink />Open</a>
                </Button>
                {typeof navigator !== "undefined" && "share" in navigator && (
                  <Button variant="secondary" size="sm" onClick={nativeShare}><Share2 />Share…</Button>
                )}
                <Button variant="ghost" size="sm" onClick={() => setConfirmOff(true)} disabled={busy}>
                  <Link2Off />Turn off
                </Button>
              </div>
            </>
          ) : (
            <>
              <p className="text-sm text-muted-foreground">
                Make a link anyone can open without signing in. You can turn it off at any time, which breaks the old link.
              </p>
              <Button onClick={create} disabled={busy}><Link2 />{busy ? "Creating…" : "Create share link"}</Button>
            </>
          )}
        </div>
      </div>
      <Dialog open={confirmOff} onOpenChange={setConfirmOff}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Turn off the share link?</DialogTitle>
            <DialogDescription>Anyone with the current link will see a "link turned off" page. You can make a new link later.</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <DialogClose asChild><Button variant="outline">Keep it</Button></DialogClose>
            <Button variant="destructive" onClick={turnOff} disabled={busy}>Turn off</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Section>
  );
}

function Methodology({ data }: { data: ImpactDashboard }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="rounded-2xl border border-amber-500/20 bg-amber-500/5 p-4">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        aria-controls="impact-methodology"
        className="flex w-full items-center gap-2 text-left text-sm font-medium"
      >
        <Info className="size-4 text-warning" aria-hidden="true" />
        <span className="grow">How these estimates are worked out</span>
        <ChevronDown className={cn("size-4 transition-transform", open && "rotate-180")} aria-hidden="true" />
      </button>
      {open && (
        <div id="impact-methodology" className="mt-3 space-y-3 text-sm text-muted-foreground">
          <p>{data.methodology}</p>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <caption className="sr-only">Footprint of making one new item, by type</caption>
              <thead>
                <tr className="text-left">
                  <th scope="col" className="py-1 pr-4 font-medium">Type</th>
                  <th scope="col" className="py-1 pr-4 font-medium">kg CO₂e per new item</th>
                  <th scope="col" className="py-1 font-medium">Litres of water</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(data.factors.by_slot).map(([slot, factor]) => (
                  <tr key={slot} className="border-t border-border/50">
                    <td className="py-1 pr-4">{SLOT_LABELS[slot as keyof typeof SLOT_LABELS] ?? slot}</td>
                    <td className="py-1 pr-4 tabular-nums">{factor.co2e_kg}</td>
                    <td className="py-1 tabular-nums">{formatNumber(factor.water_l)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div>
            <p className="font-medium text-foreground">Sources</p>
            <ul className="mt-1 list-disc space-y-0.5 pl-5">
              {data.sources.map((source) => (
                <li key={source.name}>
                  {source.url ? <a href={source.url} target="_blank" rel="noreferrer" className="underline underline-offset-2">{source.name}</a> : source.name}
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </div>
  );
}

export default function Sustainability() {
  const { data: features } = useFeatures();
  const { data, setData, error, reload } = useResource<ImpactDashboard>("/moat/impact?months=12");

  if (!isFeatureEnabled(features, "sustainability")) {
    return <EmptyState icon={Leaf} title="Impact is turned off" description="This feature isn't available right now." />;
  }

  const header = (
    <PageHeader title="Impact" description="What your wardrobe costs per wear, and what rewearing saves.">
      <Badge variant="warning" title="Footprint figures are estimates"><Info />Estimates</Badge>
    </PageHeader>
  );

  if (error) {
    return (
      <div>
        {header}
        <EmptyState icon={Leaf} title="Couldn't load your impact" description={errorMessage(error, "Please try again in a moment.")}>
          <Button onClick={reload}>Try again</Button>
        </EmptyState>
      </div>
    );
  }

  if (!data) {
    return (
      <div>
        {header}
        <SkeletonBlocks count={4} />
        <div className="mt-4 h-72 rounded-2xl border skeleton" />
      </div>
    );
  }

  const { totals } = data;
  if (totals.items === 0 && totals.total_wears === 0) {
    return (
      <div>
        {header}
        <EmptyState icon={Leaf} title="Nothing to measure yet" description="Add your clothes and log what you wear to see cost per wear and the footprint you avoid.">
          <Button asChild><Link to="/upload">Add your first item</Link></Button>
        </EmptyState>
      </div>
    );
  }

  const points = data.monthly.map((month) => ({
    label: monthLabel(month.month),
    fullLabel: monthLabel(month.month, true),
    bars: [month.wears, month.rewears],
    line: month.co2e_saved_kg,
  }));
  const slots = data.by_slot.filter((slot) => slot.items > 0 || slot.wears > 0);
  const maxSlotRewears = Math.max(0, ...slots.map((slot) => slot.rewears));
  const hasWears = totals.total_wears > 0;

  return (
    <div className="space-y-5">
      {header}

      <div className="grid grid-cols-2 gap-3 md:gap-4 lg:grid-cols-3 xl:grid-cols-6">
        <StatTile icon={Wallet} label="Wardrobe value" value={formatMoney(totals.wardrobe_value)}
          detail={`${totals.priced_items} of ${totals.items} items priced`} />
        <StatTile icon={BadgeDollarSign} label="Avg cost per wear" value={formatMoney(totals.average_cost_per_wear, 2)}
          detail={totals.average_cost_per_wear === null ? "Add prices and log wears" : "Across worn, priced items"} accent="amber" />
        <StatTile icon={Shirt} label="In use" value={formatPercent(totals.utilisation_rate)}
          detail={`Worn in the last ${totals.utilisation_window_days} days`} accent="rose" />
        <StatTile icon={Repeat} label="Rewears" value={formatNumber(totals.rewears)} detail={`${formatNumber(totals.total_wears)} wears in total`} />
        <StatTile icon={Leaf} label="CO₂e saved" value={`${formatNumber(totals.co2e_saved_kg, 1)} kg`}
          detail={`≈ ${formatNumber(data.equivalents.km_not_driven)} km not driven`} accent="emerald" />
        <StatTile icon={Droplets} label="Water saved" value={formatLitres(totals.water_saved_l)}
          detail={`≈ ${formatNumber(data.equivalents.showers)} showers`} accent="sky" />
      </div>

      <Methodology data={data} />

      <div className="grid gap-5 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <Section title="Monthly trend" description="Wears and rewears each month, with the CO₂e rewearing saved.">
          {hasWears ? (
            <TrendChart
              points={points}
              barLabels={["Wears", "Rewears"]}
              barColors={[CHART_COLORS.indigo, CHART_COLORS.emerald]}
              lineLabel="kg CO₂e saved"
              lineUnit=" kg"
              ariaLabel={`Wears, rewears and CO2e saved per month for the last ${points.length} months`}
            />
          ) : (
            <EmptyState icon={Repeat} title="No wears logged yet" description="Log outfits from Outfit Ideas or Wear history to start the trend.">
              <Button asChild variant="secondary"><Link to="/outfits">Find an outfit</Link></Button>
            </EmptyState>
          )}
        </Section>

        <Section title="Utilisation" description="How much of your wardrobe actually gets worn.">
          <div className="flex flex-col items-center gap-4 sm:flex-row xl:flex-col">
            <RingMeter value={totals.utilisation_rate} label="Worn recently" sublabel={`${totals.utilisation_window_days} days`} />
            <dl className="grid w-full grid-cols-2 gap-3 text-sm">
              <div className="rounded-xl bg-muted/50 p-3">
                <dt className="text-xs text-muted-foreground">Ever worn</dt>
                <dd className="font-semibold tabular-nums">{formatPercent(totals.ever_worn_rate)}</dd>
              </div>
              <div className="rounded-xl bg-muted/50 p-3">
                <dt className="text-xs text-muted-foreground">Unworn value</dt>
                <dd className="font-semibold tabular-nums">{formatMoney(totals.unworn_value)}</dd>
              </div>
              <div className="col-span-2 rounded-xl bg-muted/50 p-3">
                <dt className="text-xs text-muted-foreground">Given a second life</dt>
                <dd className="font-semibold tabular-nums">
                  {totals.sold_items} {totals.sold_items === 1 ? "item" : "items"} resold
                </dd>
              </div>
            </dl>
          </div>
        </Section>
      </div>

      <Section title="By type" description="Where your rewears and savings come from.">
        {slots.length === 0 ? (
          <p className="text-sm text-muted-foreground">No categorised items yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[32rem] text-sm">
              <thead>
                <tr className="text-left text-xs text-muted-foreground">
                  <th scope="col" className="pb-2 pr-3 font-medium">Type</th>
                  <th scope="col" className="pb-2 pr-3 font-medium">Items</th>
                  <th scope="col" className="pb-2 pr-3 font-medium">Value</th>
                  <th scope="col" className="pb-2 pr-3 font-medium">Wears</th>
                  <th scope="col" className="pb-2 pr-3 font-medium w-1/4">Rewears</th>
                  <th scope="col" className="pb-2 font-medium text-right">CO₂e saved</th>
                </tr>
              </thead>
              <tbody>
                {slots.map((slot) => (
                  <tr key={slot.slot} className="border-t border-border/60">
                    <th scope="row" className="py-2 pr-3 text-left font-medium">{SLOT_LABELS[slot.slot] ?? slot.slot}</th>
                    <td className="py-2 pr-3 tabular-nums">{slot.items}</td>
                    <td className="py-2 pr-3 tabular-nums">{formatMoney(slot.value)}</td>
                    <td className="py-2 pr-3 tabular-nums">{slot.wears}</td>
                    <td className="py-2 pr-3">
                      <div className="flex items-center gap-2">
                        <ShareBar value={slot.rewears} max={maxSlotRewears} color={CHART_COLORS.emerald} label={`${slot.rewears} rewears`} />
                        <span className="w-6 text-right tabular-nums text-xs">{slot.rewears}</span>
                      </div>
                    </td>
                    <td className="py-2 text-right tabular-nums">{formatNumber(slot.co2e_saved_kg, 1)} kg</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Section>

      <div className="grid gap-5 lg:grid-cols-2">
        <ItemRow
          title="Best value per wear"
          items={data.best_cost_per_wear}
          empty="Add prices to your items and log wears to see this."
          detail={(item) => `${formatMoney(item.cost_per_wear, 2)}/wear · ${item.wears}×`}
        />
        <ItemRow
          title="Highest cost per wear"
          items={data.worst_cost_per_wear}
          empty="Nothing here yet."
          detail={(item) => `${formatMoney(item.cost_per_wear, 2)}/wear · ${item.wears}×`}
        />
      </div>
      <ItemRow
        title="Waiting to be worn"
        items={data.unworn_items}
        empty="Every priced item has been worn. Nice."
        detail={(item) => `${formatMoney(item.price)} · never worn`}
      />

      <ShareSection data={data} onChange={(share) => setData((current) => (current ? { ...current, share } : current))} />
    </div>
  );
}
