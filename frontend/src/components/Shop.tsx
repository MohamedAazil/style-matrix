import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { FeatureDemoBadge } from "@/components/ui/feature-states";
import { EmptyState, PageHeader } from "@/components/ui/page-states";
import { useToast } from "@/context/ToastContext";
import { useApi } from "@/hooks/useApi";
import { errorMessage } from "@/lib/apiError";
import { formatMoney, type ClicksResponse, type GapProduct, type GapsResponse, type Slot } from "@/lib/money/api";
import { AlertTriangle, ExternalLink, Layers, Loader2, MousePointerClick, ShoppingBag, Sparkles } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";

const FILTERS: { id: Slot | null; label: string }[] = [
  { id: null, label: "All" },
  { id: "top", label: "Tops" },
  { id: "bottom", label: "Bottoms" },
  { id: "full", label: "Dresses" },
  { id: "outer", label: "Layers" },
  { id: "shoes", label: "Shoes" },
  { id: "accessory", label: "Accessories" },
];

const SLOT_NAMES: Record<Slot, string> = {
  top: "tops", bottom: "bottoms", full: "dresses", outer: "layers", shoes: "shoes", accessory: "accessories",
};

const MERCHANT_NAMES: Record<string, string> = { northline: "Northline", brightcart: "Brightcart" };
const merchantName = (merchant: string | null) => (merchant ? MERCHANT_NAMES[merchant] ?? merchant : "the store");

function UnlockBadge({ product }: { product: GapProduct }) {
  if (product.slot === "accessory") {
    return <Badge variant="secondary"><Layers />Goes with {product.goes_with}</Badge>;
  }
  return <Badge variant={product.new_outfits > 0 ? "success" : "outline"}><Sparkles />+{product.new_outfits} outfits</Badge>;
}

function PairsWith({ product }: { product: GapProduct }) {
  if (product.pairs_with.length === 0) return null;
  return (
    <div className="flex items-center gap-1.5">
      <span className="text-[11px] text-muted-foreground mr-0.5">Pairs with</span>
      {product.pairs_with.map((piece) => (
        <img key={piece.id} src={piece.url ?? ""} alt="" loading="lazy" className="size-7 rounded-md bg-tile object-contain border" />
      ))}
    </div>
  );
}

function ShopButton({ product, busy, onShop, className = "" }: {
  product: GapProduct;
  busy: boolean;
  onShop: (product: GapProduct, placement: string) => void;
  className?: string;
}) {
  return (
    <Button size="sm" className={className} disabled={busy} onClick={() => onShop(product, "shop_gaps")}
      aria-label={`Shop ${product.name} at ${merchantName(product.merchant)}`}>
      {busy ? <Loader2 className="animate-spin" /> : <ExternalLink />}
      Shop at {merchantName(product.merchant)}
    </Button>
  );
}

function ProductCard({ product, busy, onShop }: { product: GapProduct; busy: boolean; onShop: (p: GapProduct, placement: string) => void }) {
  return (
    <article className="group flex flex-col rounded-2xl border bg-card overflow-hidden transition-colors hover:border-indigo-400/50">
      <div className="relative aspect-square bg-tile">
        <img src={product.image_url} alt={product.name} loading="lazy" className="size-full object-cover" />
        <div className="absolute left-2 top-2"><UnlockBadge product={product} /></div>
        <span className="absolute right-2 top-2 rounded-full bg-black/60 px-2 py-0.5 text-[11px] font-medium text-white backdrop-blur">
          {product.match}% match
        </span>
      </div>
      <div className="flex flex-col gap-2 p-3 grow">
        <div>
          <p className="text-[11px] uppercase tracking-wide text-muted-foreground">{product.brand}</p>
          <h3 className="text-sm font-semibold leading-snug line-clamp-2">{product.name}</h3>
          <p className="text-sm mt-0.5">{formatMoney(product.price, product.currency)}</p>
        </div>
        {product.similar_item && (
          <p className="flex items-start gap-1.5 text-xs text-warning">
            <AlertTriangle className="size-3.5 mt-0.5 shrink-0" aria-hidden />
            Similar to {product.similar_item.name ? `your ${product.similar_item.name}` : "something you own"}
          </p>
        )}
        <PairsWith product={product} />
        <div className="mt-auto pt-1">
          <ShopButton product={product} busy={busy} onShop={onShop} className="w-full" />
        </div>
      </div>
    </article>
  );
}

function ShopSkeleton() {
  return (
    <div aria-busy="true" aria-label="Loading" className="space-y-6">
      <div className="h-48 rounded-2xl border skeleton" />
      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-4 gap-4">
        {Array.from({ length: 8 }, (_, index) => (
          <div key={index} className="rounded-2xl border bg-card overflow-hidden">
            <div className="aspect-square skeleton" />
            <div className="p-3 space-y-2">
              <div className="h-3 w-1/3 rounded skeleton" />
              <div className="h-4 w-2/3 rounded skeleton" />
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function Activity({ clicks }: { clicks: ClicksResponse | null }) {
  if (!clicks || clicks.total_clicks === 0) return null;
  return (
    <section aria-labelledby="shop-activity" className="mt-10 rounded-2xl border bg-card p-4 sm:p-5">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
        <h3 id="shop-activity" className="text-sm font-semibold flex items-center gap-2">
          <MousePointerClick className="size-4 text-muted-foreground" aria-hidden />
          Your shopping activity
        </h3>
        <p className="text-xs text-muted-foreground">
          {clicks.total_clicks} {clicks.total_clicks === 1 ? "visit" : "visits"} to stores · about {formatMoney(clicks.estimated_commission)} in partner commission
        </p>
      </div>
      <ul className="divide-y">
        {clicks.recent.slice(0, 5).map((click, index) => (
          <li key={`${click.product_id}-${index}`} className="flex items-center justify-between gap-3 py-2 text-sm">
            <span className="truncate">{click.name}</span>
            <span className="text-xs text-muted-foreground whitespace-nowrap">
              {merchantName(click.merchant)} · {new Date(click.created_at).toLocaleDateString()}
            </span>
          </li>
        ))}
      </ul>
      <p className="mt-3 text-[11px] text-muted-foreground">
        Store links carry a partner tag. Prices stay the same for you, and stores never see who you are.
      </p>
    </section>
  );
}

export default function Shop() {
  const [slot, setSlot] = useState<Slot | null>(null);
  const [data, setData] = useState<GapsResponse | null>(null);
  const [loadedSlot, setLoadedSlot] = useState<Slot | null | undefined>(undefined);
  const [failed, setFailed] = useState(false);
  const [clicks, setClicks] = useState<ClicksResponse | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [retry, setRetry] = useState(0);
  const { apiJson, isReady } = useApi();
  const { showToast } = useToast();

  useEffect(() => {
    if (!isReady) return;
    let isCurrent = true;
    apiJson<GapsResponse>(`/money/shop/gaps${slot ? `?slot=${slot}` : ""}`)
      .then((response) => {
        if (!isCurrent) return;
        setData(response);
        setFailed(false);
        setLoadedSlot(slot);
      })
      .catch((error) => {
        console.error(error);
        if (isCurrent) {
          setFailed(true);
          setLoadedSlot(slot);
        }
      });
    return () => {
      isCurrent = false;
    };
  }, [apiJson, isReady, slot, retry]);

  const loadClicks = useCallback(() => {
    apiJson<ClicksResponse>("/money/shop/clicks").then(setClicks).catch(() => undefined);
  }, [apiJson]);

  useEffect(() => {
    if (isReady) loadClicks();
  }, [isReady, loadClicks]);

  const shop = async (product: GapProduct, placement: string) => {
    // Open the tab now, while the click still counts as a user gesture
    const tab = window.open("about:blank", "_blank");
    setBusyId(product.id);
    try {
      const { url } = await apiJson<{ url: string }>("/money/shop/click", "POST", { product_id: product.id, placement });
      if (tab) {
        tab.opener = null;
        tab.location.href = url;
      } else {
        window.open(url, "_blank", "noopener");
      }
      loadClicks();
    } catch (error) {
      tab?.close();
      showToast(errorMessage(error, "Couldn't open the store. Please try again."), { isError: true });
    } finally {
      setBusyId(null);
    }
  };

  const loading = loadedSlot !== slot || (!data && !failed);
  const products = data?.products ?? [];
  const [hero, ...rest] = products;
  const summary = data?.summary;

  return (
    <div>
      <PageHeader title="Shop the gaps" description="Pieces that would unlock the most new outfits with what you already own.">
        <FeatureDemoBadge feature="shopping" />
      </PageHeader>

      {summary && (
        <div className="mb-5 flex flex-wrap items-center gap-x-6 gap-y-2 rounded-2xl border bg-card px-4 py-3">
          <p className="text-sm">
            <span className="text-2xl font-bold tabular-nums mr-1.5">{summary.current_outfits}</span>
            <span className="text-muted-foreground">outfits you can make today</span>
          </p>
          {summary.missing_slots.length > 0 && (
            <p className="text-sm text-warning flex items-center gap-1.5">
              <AlertTriangle className="size-4" aria-hidden />
              No {summary.missing_slots.map((missing) => SLOT_NAMES[missing]).join(" or ")} logged yet.
              <Link to="/upload" className="underline underline-offset-4 hover:text-warning">Add them</Link>
            </p>
          )}
        </div>
      )}

      <div role="group" aria-label="Filter by type" className="-mx-1 mb-6 flex gap-2 overflow-x-auto px-1 pb-1">
        {FILTERS.map((filter) => {
          const active = filter.id === slot;
          return (
            <button
              key={filter.label}
              type="button"
              aria-pressed={active}
              onClick={() => setSlot(filter.id)}
              className={`shrink-0 rounded-full border px-3.5 py-1.5 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                active ? "border-transparent bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground hover:bg-accent"
              }`}
            >
              {filter.label}
            </button>
          );
        })}
      </div>

      {failed && !loading ? (
        <EmptyState icon={ShoppingBag} title="Couldn't load suggestions" description="Please try again in a moment.">
          <Button variant="outline" onClick={() => { setLoadedSlot(undefined); setRetry((value) => value + 1); }}>Try again</Button>
        </EmptyState>
      ) : loading ? (
        <ShopSkeleton />
      ) : products.length === 0 ? (
        <EmptyState icon={ShoppingBag} title="Nothing to suggest here" description="Try another category." />
      ) : (
        <>
          {hero && (
            <section aria-label="Top pick" className="mb-8 overflow-hidden rounded-2xl border bg-linear-to-br from-indigo-500/15 via-card to-rose-500/10">
              <div className="grid sm:grid-cols-[minmax(0,240px)_1fr] gap-0">
                <div className="relative aspect-square sm:aspect-auto bg-tile">
                  <img src={hero.image_url} alt={hero.name} className="size-full object-cover" />
                </div>
                <div className="flex flex-col gap-3 p-5 sm:p-6">
                  <Badge variant="default" className="self-start"><Sparkles />Top pick for your wardrobe</Badge>
                  <h3 className="text-xl sm:text-2xl font-bold tracking-tight">{hero.headline}</h3>
                  <p className="text-sm text-muted-foreground">
                    {hero.brand} · {formatMoney(hero.price, hero.currency)} · {hero.match}% colour match with your clothes
                  </p>
                  {hero.similar_item && (
                    <p className="flex items-center gap-1.5 text-xs text-warning">
                      <AlertTriangle className="size-3.5" aria-hidden />
                      You already own something similar
                    </p>
                  )}
                  <PairsWith product={hero} />
                  <div className="mt-auto flex flex-wrap items-center gap-3 pt-2">
                    <ShopButton product={hero} busy={busyId === hero.id} onShop={(product) => shop(product, "shop_hero")} />
                    <UnlockBadge product={hero} />
                  </div>
                </div>
              </div>
            </section>
          )}

          {rest.length > 0 && (
            <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-4 gap-3 sm:gap-4">
              {rest.map((product) => (
                <ProductCard key={product.id} product={product} busy={busyId === product.id} onShop={shop} />
              ))}
            </div>
          )}
        </>
      )}

      <Activity clicks={clicks} />
    </div>
  );
}
