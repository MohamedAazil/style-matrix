import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { FeatureDemoBadge } from "@/components/ui/feature-states";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { EmptyState, PageHeader } from "@/components/ui/page-states";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/context/ToastContext";
import { useApi } from "@/hooks/useApi";
import { errorMessage } from "@/lib/apiError";
import { getCategoryName } from "@/lib/categories";
import {
  formatMoney, PLATFORMS,
  type CandidatesResponse, type Listing, type ListingsResponse, type ListingStatus, type Platform, type ResaleCandidate,
} from "@/lib/money/api";
import { CheckCircle2, ChevronDown, ExternalLink, Loader2, PackageOpen, Send, Tag, Undo2, Wand2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";

type Tab = "candidates" | "listings";

const STATUS_LABELS: Record<ListingStatus, string> = { draft: "Drafts", listed: "Live", sold: "Sold", withdrawn: "Withdrawn" };
const STATUS_VARIANTS: Record<ListingStatus, "secondary" | "success" | "default" | "outline"> = {
  draft: "secondary", listed: "success", sold: "default", withdrawn: "outline",
};

const itemTitle = (candidate: { name: string | null; category: string }) => candidate.name || getCategoryName(candidate.category);

function reasonLabel(candidate: ResaleCandidate) {
  if (candidate.reason === "never_worn") return "Never worn";
  const days = candidate.idle_days ?? 0;
  if (days >= 365) {
    const years = Math.floor(days / 365);
    return `Not worn in ${years} ${years === 1 ? "year" : "years"}`;
  }
  if (candidate.reason === "idle") return `Not worn in ${Math.max(1, Math.floor(days / 30))} months`;
  return `Worn ${candidate.wear_count} ${candidate.wear_count === 1 ? "time" : "times"}`;
}

function StatTile({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-2xl border bg-card p-4">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="text-2xl font-bold tabular-nums mt-1">{value}</p>
      {hint && <p className="text-[11px] text-muted-foreground mt-0.5">{hint}</p>}
    </div>
  );
}

function PriceBreakdown({ candidate }: { candidate: ResaleCandidate }) {
  const suggested = candidate.suggested;
  return (
    <details className="group text-xs">
      <summary className="flex cursor-pointer list-none items-center gap-1 text-muted-foreground hover:text-foreground [&::-webkit-details-marker]:hidden">
        How we priced it
        <ChevronDown className="size-3 transition-transform group-open:rotate-180" aria-hidden />
      </summary>
      <dl className="mt-2 grid grid-cols-[1fr_auto] gap-x-3 gap-y-1 rounded-lg bg-muted/50 p-2.5">
        <dt className="text-muted-foreground">{suggested.retail_known ? "You paid" : "Typical retail"}</dt>
        <dd className="text-right tabular-nums">{formatMoney(suggested.retail)}</dd>
        <dt className="text-muted-foreground">Resale value kept</dt>
        <dd className="text-right tabular-nums">{Math.round(suggested.retention * 100)}%</dd>
        <dt className="text-muted-foreground">Age ({suggested.age_months} mo)</dt>
        <dd className="text-right tabular-nums">x{suggested.age_factor}</dd>
        <dt className="font-medium">Suggested</dt>
        <dd className="text-right font-medium tabular-nums">{formatMoney(suggested.price)}</dd>
      </dl>
    </details>
  );
}

function CandidateCard({ candidate, onList }: { candidate: ResaleCandidate; onList: (candidate: ResaleCandidate) => void }) {
  const open = candidate.listings;
  return (
    <article className="flex flex-col rounded-2xl border bg-card overflow-hidden">
      <div className="relative aspect-square bg-tile">
        {candidate.item.url && <img src={candidate.item.url} alt="" loading="lazy" className="size-full object-contain" />}
        <Badge variant={candidate.reason === "never_worn" ? "warning" : "secondary"} className="absolute left-2 top-2">
          {reasonLabel(candidate)}
        </Badge>
      </div>
      <div className="flex grow flex-col gap-2 p-3">
        <div className="flex items-start justify-between gap-2">
          <h3 className="text-sm font-semibold leading-snug line-clamp-2">{itemTitle(candidate.item)}</h3>
          <span className="text-sm font-bold text-success tabular-nums whitespace-nowrap">{formatMoney(candidate.suggested.price)}</span>
        </div>
        <PriceBreakdown candidate={candidate} />
        <div className="mt-auto pt-1">
          {open.length > 0 ? (
            <Button size="sm" variant="outline" className="w-full" onClick={() => onList(candidate)}>
              <Tag />
              {open.some((listing) => listing.status === "listed") ? "Listed" : "Draft"} on {open.map((listing) => listing.platform_name).join(", ")}
            </Button>
          ) : (
            <Button size="sm" className="w-full" onClick={() => onList(candidate)}>
              <Wand2 />
              Create listing
            </Button>
          )}
        </div>
      </div>
    </article>
  );
}

// --- Listing dialog -----------------------------------------------------------

function ListingDialog({ candidate, onClose, onChanged }: {
  candidate: ResaleCandidate | null;
  onClose: () => void;
  onChanged: () => void;
}) {
  const { apiJson } = useApi();
  const { showToast } = useToast();
  const [listing, setListing] = useState<Listing | null>(null);
  const [creating, setCreating] = useState<Platform | null>(null);
  const [saving, setSaving] = useState<"draft" | "publish" | null>(null);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [price, setPrice] = useState("");

  const edit = (next: Listing) => {
    setListing(next);
    setTitle(next.title);
    setDescription(next.description ?? "");
    setPrice(next.price != null ? String(next.price) : "");
  };

  const close = () => {
    setListing(null);
    onClose();
  };

  const choose = async (platform: Platform) => {
    if (!candidate) return;
    setCreating(platform);
    try {
      edit(await apiJson<Listing>("/money/resale/drafts", "POST", { item_id: candidate.item.id, platform }));
      onChanged();
    } catch (error) {
      showToast(errorMessage(error, "Couldn't write the listing. Please try again."), { isError: true });
    } finally {
      setCreating(null);
    }
  };

  const priceValue = Number(price);
  const valid = title.trim().length >= 3 && priceValue > 0;

  const save = async (publish: boolean) => {
    if (!listing || !valid) return;
    setSaving(publish ? "publish" : "draft");
    try {
      let current = listing;
      if (current.status === "draft") {
        current = await apiJson<Listing>(`/money/resale/listings/${listing.id}`, "PATCH", {
          title: title.trim(), description, price: priceValue,
        });
      }
      if (publish && current.status === "draft") {
        current = await apiJson<Listing>(`/money/resale/listings/${listing.id}/publish`, "POST");
        showToast(`Listed on ${current.platform_name} for ${formatMoney(current.price)}`);
      } else {
        showToast("Draft saved");
      }
      onChanged();
      close();
    } catch (error) {
      showToast(errorMessage(error, "Couldn't save the listing."), { isError: true });
    } finally {
      setSaving(null);
    }
  };

  const existing = candidate?.listings ?? [];
  const editable = listing?.status === "draft";

  return (
    <Dialog open={candidate !== null} onOpenChange={(isOpen) => !isOpen && close()}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-xl">
        {candidate && (
          <>
            <DialogHeader>
              <DialogTitle>{listing ? `Your ${listing.platform_name} listing` : "Sell this piece"}</DialogTitle>
              <DialogDescription>
                {listing
                  ? "We wrote a listing for you. Tweak anything before it goes live."
                  : `Pick a marketplace. We'll write the title and description and suggest ${formatMoney(candidate.suggested.price)}.`}
              </DialogDescription>
            </DialogHeader>

            <div className="mb-5 flex items-center gap-3 rounded-xl border bg-muted/30 p-2.5">
              {candidate.item.url && <img loading="lazy" decoding="async" src={candidate.item.url} alt="" className="size-14 rounded-lg bg-tile object-contain" />}
              <div className="min-w-0">
                <p className="text-sm font-semibold truncate">{itemTitle(candidate.item)}</p>
                <p className="text-xs text-muted-foreground">{reasonLabel(candidate)}</p>
              </div>
            </div>

            {!listing ? (
              <div role="radiogroup" aria-label="Marketplace" className="grid gap-2 sm:grid-cols-3">
                {PLATFORMS.map((platform) => {
                  const open = existing.find((item) => item.platform === platform.id);
                  return (
                    <button
                      key={platform.id}
                      type="button"
                      role="radio"
                      aria-checked={false}
                      disabled={creating !== null}
                      onClick={() => (open ? edit(open) : choose(platform.id))}
                      className="flex flex-col items-start gap-1 rounded-xl border p-3 text-left transition-colors hover:border-indigo-400/60 hover:bg-accent disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      <span className="flex w-full items-center justify-between font-semibold">
                        {platform.name}
                        {creating === platform.id && <Loader2 className="size-4 animate-spin" aria-label="Writing listing" />}
                        {open && <Badge variant={STATUS_VARIANTS[open.status]}>{open.status === "listed" ? "Live" : "Draft"}</Badge>}
                      </span>
                      <span className="text-xs text-muted-foreground">{platform.hint}</span>
                    </button>
                  );
                })}
              </div>
            ) : (
              <form
                className="space-y-4"
                onSubmit={(event) => {
                  event.preventDefault();
                  save(true);
                }}
              >
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between">
                    <Label htmlFor="listing-title">Title</Label>
                    <span className="text-[11px] text-muted-foreground tabular-nums">{title.length}/80</span>
                  </div>
                  <Input id="listing-title" value={title} maxLength={80} disabled={!editable} onChange={(event) => setTitle(event.target.value)} />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="listing-description">Description</Label>
                  <Textarea id="listing-description" rows={6} value={description} maxLength={1500} disabled={!editable}
                    onChange={(event) => setDescription(event.target.value)} />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="listing-price">Price (USD)</Label>
                  <div className="flex items-center gap-3">
                    <Input id="listing-price" type="number" inputMode="decimal" min="1" step="0.5" className="max-w-36"
                      value={price} disabled={!editable} onChange={(event) => setPrice(event.target.value)} />
                    {listing.suggested_price != null && (
                      <button type="button" disabled={!editable} onClick={() => setPrice(String(listing.suggested_price))}
                        className="text-xs text-brand hover:text-brand-soft disabled:opacity-50">
                        Suggested {formatMoney(listing.suggested_price)}
                      </button>
                    )}
                  </div>
                </div>
                {listing.status === "listed" && listing.external_url && (
                  <a href={listing.external_url} target="_blank" rel="noopener noreferrer"
                    className="inline-flex items-center gap-1.5 text-sm text-brand hover:text-brand-soft">
                    View on {listing.platform_name} <ExternalLink className="size-3.5" />
                  </a>
                )}
                <DialogFooter>
                  <Button type="button" variant="ghost" onClick={() => setListing(null)}>Back</Button>
                  {editable && (
                    <>
                      <Button type="button" variant="outline" disabled={!valid || saving !== null} onClick={() => save(false)}>
                        {saving === "draft" && <Loader2 className="animate-spin" />}
                        Save draft
                      </Button>
                      <Button type="submit" disabled={!valid || saving !== null}>
                        {saving === "publish" ? <Loader2 className="animate-spin" /> : <Send />}
                        Publish to {listing.platform_name}
                      </Button>
                    </>
                  )}
                </DialogFooter>
              </form>
            )}
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}

// --- Sold dialog --------------------------------------------------------------

function SoldDialog({ listing, onClose, onSold }: { listing: Listing | null; onClose: () => void; onSold: () => void }) {
  const { apiJson } = useApi();
  const { showToast } = useToast();
  const [price, setPrice] = useState("");
  const [busy, setBusy] = useState(false);

  const close = () => {
    setPrice("");
    onClose();
  };

  const submit = async () => {
    if (!listing) return;
    setBusy(true);
    try {
      const value = Number(price);
      await apiJson(`/money/resale/listings/${listing.id}/sold`, "POST", value > 0 ? { price: value } : {});
      showToast(`Sold! ${formatMoney(value > 0 ? value : listing.price)} earned, and it's out of your wardrobe.`);
      onSold();
      close();
    } catch (error) {
      showToast(errorMessage(error, "Couldn't mark it as sold."), { isError: true });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={listing !== null} onOpenChange={(isOpen) => {
      if (!isOpen) close();
    }}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Mark as sold</DialogTitle>
          <DialogDescription>It leaves your wardrobe and outfit suggestions. Other listings for it are closed.</DialogDescription>
        </DialogHeader>
        <form
          onSubmit={(event) => {
            event.preventDefault();
            submit();
          }}
          className="space-y-1.5"
        >
          <Label htmlFor="sold-price">Final sale price (USD)</Label>
          <Input id="sold-price" type="number" inputMode="decimal" min="1" step="0.5" placeholder={listing?.price != null ? String(listing.price) : ""}
            value={price} onChange={(event) => setPrice(event.target.value)} autoFocus />
          <p className="text-xs text-muted-foreground">Leave empty to keep the asking price.</p>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={close}>Cancel</Button>
            <Button type="submit" disabled={busy}>
              {busy ? <Loader2 className="animate-spin" /> : <CheckCircle2 />}
              Mark sold
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

// --- Listings tab -------------------------------------------------------------

function ListingRow({ listing, busy, onPublish, onWithdraw, onSold, onEdit }: {
  listing: Listing;
  busy: boolean;
  onPublish: (listing: Listing) => void;
  onWithdraw: (listing: Listing) => void;
  onSold: (listing: Listing) => void;
  onEdit: (listing: Listing) => void;
}) {
  return (
    <li className="flex flex-col gap-3 rounded-2xl border bg-card p-3 sm:flex-row sm:items-center">
      <div className="flex min-w-0 grow items-center gap-3">
        {listing.item?.url && <img src={listing.item.url} alt="" loading="lazy" className="size-14 shrink-0 rounded-lg bg-tile object-contain" />}
        <div className="min-w-0">
          <p className="text-sm font-semibold truncate">{listing.title}</p>
          <p className="text-xs text-muted-foreground flex flex-wrap items-center gap-x-2">
            <span>{listing.platform_name}</span>
            <span className="tabular-nums">{formatMoney(listing.price, listing.currency)}</span>
            {listing.sold_at && <span>Sold {new Date(listing.sold_at).toLocaleDateString()}</span>}
          </p>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2 sm:justify-end">
        {listing.status === "listed" && listing.external_url && (
          <Button asChild size="sm" variant="ghost">
            <a href={listing.external_url} target="_blank" rel="noopener noreferrer" aria-label={`View listing on ${listing.platform_name}`}>
              <ExternalLink />View
            </a>
          </Button>
        )}
        {listing.status === "draft" && (
          <>
            <Button size="sm" variant="ghost" onClick={() => onEdit(listing)}>Edit</Button>
            <Button size="sm" disabled={busy} onClick={() => onPublish(listing)}>
              {busy ? <Loader2 className="animate-spin" /> : <Send />}Publish
            </Button>
          </>
        )}
        {listing.status === "listed" && (
          <Button size="sm" disabled={busy} onClick={() => onSold(listing)}><CheckCircle2 />Mark sold</Button>
        )}
        {(listing.status === "draft" || listing.status === "listed") && (
          <Button size="sm" variant="outline" disabled={busy} onClick={() => onWithdraw(listing)} aria-label={`Withdraw ${listing.title}`}>
            <Undo2 />{listing.status === "draft" ? "Discard" : "Withdraw"}
          </Button>
        )}
      </div>
    </li>
  );
}

// --- Page ---------------------------------------------------------------------

export default function Resell() {
  const [tab, setTab] = useState<Tab>("candidates");
  const [candidates, setCandidates] = useState<CandidatesResponse | null>(null);
  const [listings, setListings] = useState<ListingsResponse | null>(null);
  const [failed, setFailed] = useState(false);
  const [active, setActive] = useState<ResaleCandidate | null>(null);
  const [selling, setSelling] = useState<Listing | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [searchParams, setSearchParams] = useSearchParams();
  const { apiJson, isReady } = useApi();
  const { showToast } = useToast();

  const reload = useCallback(() => {
    Promise.all([
      apiJson<CandidatesResponse>("/money/resale/candidates"),
      apiJson<ListingsResponse>("/money/resale/listings"),
    ])
      .then(([nextCandidates, nextListings]) => {
        setCandidates(nextCandidates);
        setListings(nextListings);
        setFailed(false);
      })
      .catch((error) => {
        console.error(error);
        setFailed(true);
      });
  }, [apiJson]);

  useEffect(() => {
    if (isReady) reload();
  }, [isReady, reload]);

  // Opened from elsewhere with ?item=ID
  const itemParam = searchParams.get("item");
  useEffect(() => {
    if (!isReady || !itemParam) return;
    let isCurrent = true;
    apiJson<ResaleCandidate>(`/money/resale/items/${encodeURIComponent(itemParam)}`)
      .then((candidate) => {
        if (isCurrent) setActive(candidate);
      })
      .catch((error) => showToast(errorMessage(error, "Couldn't find that item."), { isError: true }))
      .finally(() => {
        if (isCurrent) setSearchParams((params) => {
          params.delete("item");
          return params;
        }, { replace: true });
      });
    return () => {
      isCurrent = false;
    };
  }, [isReady, itemParam, apiJson, showToast, setSearchParams]);

  const act = async (listing: Listing, action: "publish" | "withdraw") => {
    setBusyId(listing.id);
    try {
      const updated = await apiJson<Listing>(`/money/resale/listings/${listing.id}/${action}`, "POST");
      // Show the new state straight away, then refresh the totals
      setListings((current) => current && {
        ...current,
        listings: current.listings.map((row) => (row.id === updated.id ? updated : row)),
      });
      showToast(action === "publish" ? `Live on ${updated.platform_name}` : "Listing closed");
      reload();
    } catch (error) {
      showToast(errorMessage(error), { isError: true });
    } finally {
      setBusyId(null);
    }
  };

  const editListing = (listing: Listing) => {
    const candidate = candidates?.candidates.find((entry) => entry.item.id === listing.item_id);
    if (candidate) {
      setActive(candidate);
      return;
    }
    apiJson<ResaleCandidate>(`/money/resale/items/${listing.item_id}`).then(setActive)
      .catch((error) => showToast(errorMessage(error), { isError: true }));
  };

  const loading = !failed && (!candidates || !listings);
  const grouped = (["draft", "listed", "sold", "withdrawn"] as ListingStatus[])
    .map((status) => ({ status, rows: listings?.listings.filter((listing) => listing.status === status) ?? [] }))
    .filter((group) => group.rows.length > 0);
  const openCount = (listings?.stats.drafts ?? 0) + (listings?.stats.listed ?? 0);

  return (
    <div>
      <PageHeader title="Resell" description="Turn clothes you never wear into cash, with listings written for you.">
        <FeatureDemoBadge feature="resale" />
      </PageHeader>

      {failed ? (
        <EmptyState icon={Tag} title="Couldn't load your resale corner" description="Please try again in a moment.">
          <Button variant="outline" onClick={reload}>Try again</Button>
        </EmptyState>
      ) : loading ? (
        <div aria-busy="true" aria-label="Loading" className="space-y-6">
          <div className="grid grid-cols-3 gap-3">
            {Array.from({ length: 3 }, (_, index) => <div key={index} className="h-24 rounded-2xl border skeleton" />)}
          </div>
          <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-4 gap-4">
            {Array.from({ length: 4 }, (_, index) => <div key={index} className="aspect-[3/4] rounded-2xl border skeleton" />)}
          </div>
        </div>
      ) : (
        <>
          <div className="mb-6 grid grid-cols-1 gap-3 sm:grid-cols-3">
            <StatTile label="Could be worth" value={formatMoney(candidates!.potential_value)}
              hint={`${candidates!.candidates.length} ${candidates!.candidates.length === 1 ? "piece" : "pieces"} to consider`} />
            <StatTile label="Listed, asking" value={formatMoney(listings!.stats.asking)} hint={`${listings!.stats.listed} live`} />
            <StatTile label="Earned so far" value={formatMoney(listings!.stats.earned)} hint={`${listings!.stats.sold} sold`} />
          </div>

          <div role="tablist" aria-label="Resale" className="mb-5 inline-flex rounded-xl border bg-card p-1">
            {([["candidates", "Ready to sell", candidates!.candidates.length], ["listings", "Listings", openCount]] as const).map(([id, label, count]) => (
              <button
                key={id}
                role="tab"
                type="button"
                id={`tab-${id}`}
                aria-selected={tab === id}
                aria-controls={`panel-${id}`}
                onClick={() => setTab(id)}
                className={`rounded-lg px-3.5 py-1.5 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                  tab === id ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {label}
                {count > 0 && <span className="ml-1.5 tabular-nums opacity-70">{count}</span>}
              </button>
            ))}
          </div>

          {tab === "candidates" ? (
            <div role="tabpanel" id="panel-candidates" aria-labelledby="tab-candidates">
              {candidates!.candidates.length === 0 ? (
                <EmptyState icon={PackageOpen} title="Everything is getting worn"
                  description={`Pieces you haven't worn in ${Math.round(candidates!.idle_days / 30)} months, or never, show up here.`} />
              ) : (
                <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-4 gap-3 sm:gap-4">
                  {candidates!.candidates.map((candidate) => (
                    <CandidateCard key={candidate.item.id} candidate={candidate} onList={setActive} />
                  ))}
                </div>
              )}
            </div>
          ) : (
            <div role="tabpanel" id="panel-listings" aria-labelledby="tab-listings" className="space-y-6">
              {grouped.length === 0 ? (
                <EmptyState icon={Tag} title="No listings yet" description="Create one from the Ready to sell tab.">
                  <Button variant="outline" onClick={() => setTab("candidates")}>See what to sell</Button>
                </EmptyState>
              ) : grouped.map((group) => (
                <section key={group.status} aria-labelledby={`group-${group.status}`}>
                  <h3 id={`group-${group.status}`} className="mb-2 flex items-center gap-2 text-sm font-semibold">
                    {STATUS_LABELS[group.status]}
                    <Badge variant={STATUS_VARIANTS[group.status]}>{group.rows.length}</Badge>
                  </h3>
                  <ul className="space-y-2">
                    {group.rows.map((listing) => (
                      <ListingRow key={listing.id} listing={listing} busy={busyId === listing.id}
                        onPublish={(row) => act(row, "publish")} onWithdraw={(row) => act(row, "withdraw")}
                        onSold={setSelling} onEdit={editListing} />
                    ))}
                  </ul>
                </section>
              ))}
            </div>
          )}
        </>
      )}

      <ListingDialog candidate={active} onClose={() => setActive(null)} onChanged={reload} />
      <SoldDialog listing={selling} onClose={() => setSelling(null)} onSold={reload} />
    </div>
  );
}
