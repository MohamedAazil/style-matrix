import ItemPicker from "@/components/social/ItemPicker";
import OutfitCollage from "@/components/social/OutfitCollage";
import { formatDate } from "@/components/social/StylistFormat";
import { StylistAvatar, StylistStatusBadge } from "@/components/social/StylistStatus";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { DemoBadge, FeatureDemoBadge } from "@/components/ui/feature-states";
import { Label } from "@/components/ui/label";
import { EmptyState, PageHeader, SkeletonGrid } from "@/components/ui/page-states";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/context/ToastContext";
import { useApi } from "@/hooks/useApi";
import { errorMessage } from "@/lib/apiError";
import { featureMode, useFeatures } from "@/lib/features";
import { formatMoney } from "@/lib/social/format";
import type { StylistProfile, StylistRequest } from "@/lib/social/types";
import { BriefcaseBusiness, CheckCircle2, ChevronDown, ClipboardList, CreditCard, Star, Users } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

const MAX_ITEMS = 30;

type Step = "items" | "checkout" | "done";

function BookingDialog({ stylist, feeRate, onClose, onBooked }: {
  stylist: StylistProfile;
  feeRate: number;
  onClose: () => void;
  onBooked: (request: StylistRequest) => void;
}) {
  const { apiJson } = useApi();
  const { showToast } = useToast();
  const { data: features } = useFeatures();
  const isDemo = featureMode(features, "stylists") === "demo";
  const [step, setStep] = useState<Step>("items");
  const [itemIds, setItemIds] = useState<number[]>([]);
  const [goals, setGoals] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<StylistRequest | null>(null);

  const pay = async () => {
    setBusy(true);
    try {
      const created = await apiJson<StylistRequest>("/social/stylist-requests", "POST", {
        stylist_id: stylist.id, item_ids: itemIds, goals: goals.trim() || null,
      });
      try {
        const paid = await apiJson<StylistRequest>(`/social/stylist-requests/${created.id}/pay`, "POST");
        setResult(paid);
        onBooked(paid);
        setStep("done");
      } catch (error) {
        onBooked(created);
        showToast(errorMessage(error, "Payment failed. You can retry from My reviews."), { isError: true });
        onClose();
      }
    } catch (error) {
      showToast(errorMessage(error, "Couldn't create the request."), { isError: true });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent side="bottom" className="md:left-1/2 md:top-1/2 md:bottom-auto md:inset-x-auto md:w-[calc(100%-2rem)] md:max-w-2xl md:-translate-x-1/2 md:-translate-y-1/2 md:rounded-2xl">
        <DialogHeader>
          <DialogTitle>
            {step === "done" ? "Review booked" : `Book a review with ${stylist.name}`}
          </DialogTitle>
          <DialogDescription>
            {step === "items" && "Step 1 of 2: choose the clothes to share and tell them what you're after."}
            {step === "checkout" && "Step 2 of 2: confirm and pay."}
            {step === "done" && "You'll get a notification when the review is ready."}
          </DialogDescription>
        </DialogHeader>

        {step === "items" && (
          <div className="space-y-5">
            <div>
              <p className="mb-2 text-sm font-medium">Items to share</p>
              <p className="mb-3 text-xs text-muted-foreground">The stylist only sees the items you pick here, nothing else from your wardrobe.</p>
              <ItemPicker selected={itemIds} onChange={setItemIds} max={MAX_ITEMS} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="stylist-goals">Your goals</Label>
              <Textarea
                id="stylist-goals"
                value={goals}
                maxLength={2000}
                onChange={(event) => setGoals(event.target.value)}
                placeholder="e.g. More outfits for the office, and what to wear to a summer wedding"
              />
            </div>
            <DialogFooter>
              <Button variant="ghost" onClick={onClose}>Cancel</Button>
              <Button disabled={itemIds.length === 0} onClick={() => setStep("checkout")}>Continue</Button>
            </DialogFooter>
          </div>
        )}

        {step === "checkout" && (
          <div className="space-y-4">
            {isDemo && <DemoBadge label="Demo payment – no card is charged" />}
            <dl className="rounded-xl border divide-y text-sm">
              <div className="flex justify-between px-4 py-3">
                <dt className="text-muted-foreground">Wardrobe review ({itemIds.length} item{itemIds.length === 1 ? "" : "s"})</dt>
                <dd>{formatMoney(stylist.price_cents, stylist.currency)}</dd>
              </div>
              <div className="flex justify-between px-4 py-3 text-muted-foreground">
                <dt>Platform fee ({Math.round(feeRate * 100)}%, included)</dt>
                <dd>{formatMoney(stylist.platform_fee_cents, stylist.currency)}</dd>
              </div>
              <div className="flex justify-between px-4 py-3 text-muted-foreground">
                <dt>{stylist.name} receives</dt>
                <dd>{formatMoney(stylist.stylist_payout_cents, stylist.currency)}</dd>
              </div>
              <div className="flex justify-between px-4 py-3 font-semibold">
                <dt>Total</dt>
                <dd>{formatMoney(stylist.price_cents, stylist.currency)}</dd>
              </div>
            </dl>
            {goals.trim() && <p className="text-sm text-muted-foreground whitespace-pre-line">“{goals.trim()}”</p>}
            <DialogFooter>
              <Button variant="ghost" disabled={busy} onClick={() => setStep("items")}>Back</Button>
              <Button disabled={busy} onClick={pay}>
                <CreditCard /> {busy ? "Processing..." : `Pay ${formatMoney(stylist.price_cents, stylist.currency)}`}
              </Button>
            </DialogFooter>
          </div>
        )}

        {step === "done" && result && (
          <div className="flex flex-col items-center text-center py-4">
            <CheckCircle2 className="size-12 text-success mb-3" />
            <p className="font-semibold">
              {result.status === "completed" ? `${stylist.name} has already replied!` : `${stylist.name} will review your wardrobe soon.`}
            </p>
            <p className="text-sm text-muted-foreground mt-1">Payment reference {result.payment_reference}</p>
            <DialogFooter className="w-full">
              <Button onClick={onClose}>{result.status === "completed" ? "See the review" : "Done"}</Button>
            </DialogFooter>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}

function StylistCard({ stylist, onBook }: { stylist: StylistProfile; onBook: () => void }) {
  return (
    <article className="rounded-2xl border bg-card p-5 flex flex-col gap-4">
      <div className="flex items-start gap-4">
        <StylistAvatar name={stylist.name} url={stylist.avatar_url} />
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="font-semibold">{stylist.name}</h3>
            {stylist.is_demo && <Badge variant="outline">Demo stylist</Badge>}
          </div>
          {stylist.headline && <p className="text-sm text-muted-foreground mt-0.5">{stylist.headline}</p>}
          {stylist.rating != null && (
            <p className="mt-1 flex items-center gap-1 text-xs text-muted-foreground">
              <Star className="size-3.5 fill-amber-400 text-warning" aria-hidden />
              <span className="font-medium text-foreground">{stylist.rating.toFixed(1)}</span>
              <span>({stylist.review_count} reviews)</span>
            </p>
          )}
        </div>
      </div>
      {stylist.bio && <p className="text-sm text-muted-foreground line-clamp-3">{stylist.bio}</p>}
      {stylist.specialties.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {stylist.specialties.map((tag) => <Badge key={tag} variant="secondary">{tag}</Badge>)}
        </div>
      )}
      <div className="mt-auto flex items-center justify-between gap-3 pt-2">
        <p><span className="text-lg font-bold">{formatMoney(stylist.price_cents, stylist.currency)}</span> <span className="text-xs text-muted-foreground">per review</span></p>
        <Button onClick={onBook} aria-label={`Book a review with ${stylist.name}`}>Book a review</Button>
      </div>
    </article>
  );
}

function RequestCard({ request, open, onToggle, onChanged }: {
  request: StylistRequest;
  open: boolean;
  onToggle: () => void;
  onChanged: (request: StylistRequest) => void;
}) {
  const { apiJson } = useApi();
  const { showToast } = useToast();
  const [busy, setBusy] = useState(false);

  const act = async (action: "pay" | "cancel") => {
    setBusy(true);
    try {
      const updated = await apiJson<StylistRequest>(`/social/stylist-requests/${request.id}/${action}`, "POST");
      onChanged(updated);
      showToast(action === "pay" ? "Payment complete" : "Request canceled");
    } catch (error) {
      showToast(errorMessage(error), { isError: true });
    } finally {
      setBusy(false);
    }
  };

  const stylist = request.stylist;
  return (
    <li id={`request-${request.id}`} className="rounded-2xl border bg-card overflow-hidden scroll-mt-24">
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={open}
        className="w-full flex items-center gap-3 p-4 text-left hover:bg-accent/30"
      >
        {stylist && <StylistAvatar name={stylist.name} url={stylist.avatar_url} size="size-10" />}
        <div className="min-w-0 grow">
          <p className="font-medium truncate">{stylist?.name ?? "Stylist"}</p>
          <p className="text-xs text-muted-foreground">{formatDate(request.created_at)} · {request.item_count} items · {formatMoney(request.price_cents, request.currency)}</p>
        </div>
        <StylistStatusBadge status={request.status} />
        <ChevronDown className={`size-4 shrink-0 text-muted-foreground transition ${open ? "rotate-180" : ""}`} />
      </button>

      {request.status === "pending_payment" && (
        <div className="flex flex-wrap gap-2 px-4 pb-4">
          <Button size="sm" disabled={busy} onClick={() => act("pay")}><CreditCard /> Pay {formatMoney(request.price_cents, request.currency)}</Button>
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => act("cancel")}>Cancel</Button>
        </div>
      )}
      {request.status === "paid" && !open && (
        <div className="px-4 pb-4">
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => act("cancel")}>Cancel request</Button>
        </div>
      )}

      {open && (
        <div className="border-t p-4 space-y-5">
          {request.goals && (
            <div>
              <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground mb-1">Your goals</p>
              <p className="text-sm whitespace-pre-line">{request.goals}</p>
            </div>
          )}
          {request.notes ? (
            <div>
              <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground mb-1">Stylist notes</p>
              <p className="text-sm whitespace-pre-line rounded-xl bg-muted/40 p-4">{request.notes}</p>
            </div>
          ) : (
            request.status !== "canceled" && request.status !== "pending_payment" && (
              <p className="text-sm text-muted-foreground">Your stylist hasn't replied yet. We'll let you know when they do.</p>
            )
          )}
          {request.recommended_outfits.length > 0 && (
            <div>
              <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground mb-2">Recommended outfits</p>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                {request.recommended_outfits.map((outfit, index) => (
                  <div key={index} className="rounded-xl border overflow-hidden">
                    <p className="px-3 py-2 text-sm font-medium">{outfit.name}</p>
                    <OutfitCollage items={outfit.items} showLabels />
                  </div>
                ))}
              </div>
            </div>
          )}
          <div>
            <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground mb-2">Shared items</p>
            <div className="grid grid-cols-5 sm:grid-cols-8 gap-1.5">
              {request.items.map((item) => (
                <div key={item.id} className="aspect-square rounded-lg bg-tile overflow-hidden">
                  <img src={item.url} alt="" loading="lazy" className="h-full w-full object-contain" />
                </div>
              ))}
            </div>
          </div>
          <dl className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
            <div><dt className="text-muted-foreground">Price</dt><dd>{formatMoney(request.price_cents, request.currency)}</dd></div>
            <div><dt className="text-muted-foreground">Platform fee</dt><dd>{formatMoney(request.platform_fee_cents, request.currency)}</dd></div>
            {request.payment_reference && <div className="col-span-2"><dt className="text-muted-foreground">Payment reference</dt><dd className="font-mono truncate">{request.payment_reference}</dd></div>}
          </dl>
          {request.status === "paid" && (
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => act("cancel")}>Cancel request</Button>
          )}
        </div>
      )}
    </li>
  );
}

export default function Stylists() {
  const { apiJson, isReady } = useApi();
  const [searchParams] = useSearchParams();
  const [stylists, setStylists] = useState<StylistProfile[] | null>(null);
  const [feeRate, setFeeRate] = useState(0.2);
  const [requests, setRequests] = useState<StylistRequest[] | null>(null);
  const [error, setError] = useState("");
  const [booking, setBooking] = useState<StylistProfile | null>(null);
  const [openId, setOpenId] = useState<number | null>(() => Number(searchParams.get("request")) || null);

  const load = useCallback(() => {
    Promise.all([
      apiJson<{ results: StylistProfile[]; platform_fee_rate: number }>("/social/stylists"),
      apiJson<{ results: StylistRequest[] }>("/social/stylist-requests"),
    ])
      .then(([market, mine]) => {
        setStylists(market.results);
        setFeeRate(market.platform_fee_rate);
        setRequests(mine.results);
      })
      .catch((err) => setError(errorMessage(err, "Couldn't load stylists.")));
  }, [apiJson]);

  useEffect(() => {
    if (isReady) load();
  }, [isReady, load]);

  // Deep link from a notification: open and scroll to the request
  const requestedId = Number(searchParams.get("request")) || null;
  useEffect(() => {
    if (!requestedId || !requests) return;
    document.getElementById(`request-${requestedId}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [requestedId, requests]);

  const upsert = (request: StylistRequest) => {
    setRequests((current) => {
      const list = current ?? [];
      return list.some((entry) => entry.id === request.id)
        ? list.map((entry) => (entry.id === request.id ? request : entry))
        : [request, ...list];
    });
  };

  return (
    <div className="pb-10">
      <PageHeader title="Stylists" description="Book a professional stylist to review your wardrobe and build outfits from what you own.">
        <FeatureDemoBadge feature="stylists" />
        <Button size="sm" variant="outline" asChild>
          <Link to="/stylist-desk"><BriefcaseBusiness /> I'm a stylist</Link>
        </Button>
      </PageHeader>

      {error && (
        <EmptyState icon={Users} title="Something went wrong" description={error}>
          <Button variant="secondary" onClick={() => { setError(""); load(); }}>Try again</Button>
        </EmptyState>
      )}

      {!error && (
        <>
          <section aria-labelledby="stylists-heading">
            <h3 id="stylists-heading" className="sr-only">Available stylists</h3>
            {!stylists ? (
              <SkeletonGrid count={4} />
            ) : stylists.length === 0 ? (
              <EmptyState icon={Users} title="No stylists available right now" description="Check back soon." />
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
                {stylists.map((stylist) => <StylistCard key={stylist.id} stylist={stylist} onBook={() => setBooking(stylist)} />)}
              </div>
            )}
          </section>

          <section aria-labelledby="reviews-heading" className="mt-10">
            <div className="flex flex-wrap items-end justify-between gap-2 mb-4">
              <h3 id="reviews-heading" className="text-lg font-semibold">My reviews</h3>
              <Link to="/stylist-desk" className="text-sm text-brand hover:text-brand-soft">Are you a stylist? Open the stylist desk</Link>
            </div>
            {!requests ? (
              <div aria-busy="true" className="space-y-2">
                {[0, 1].map((index) => <div key={index} className="h-18 rounded-2xl skeleton" />)}
              </div>
            ) : requests.length === 0 ? (
              <EmptyState icon={ClipboardList} title="No reviews yet" description="Book a stylist above and their notes and outfits will appear here." />
            ) : (
              <ul className="space-y-3">
                {requests.map((request) => (
                  <RequestCard
                    key={request.id}
                    request={request}
                    open={openId === request.id}
                    onToggle={() => setOpenId(openId === request.id ? null : request.id)}
                    onChanged={upsert}
                  />
                ))}
              </ul>
            )}
          </section>
        </>
      )}

      {booking && <BookingDialog
        key={booking.id}
        stylist={booking}
        feeRate={feeRate}
        onClose={() => setBooking(null)}
        onBooked={(request) => {
          upsert(request);
          setOpenId(request.id);
        }}
      />}
    </div>
  );
}
