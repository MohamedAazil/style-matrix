import OutfitCollage from "@/components/social/OutfitCollage";
import { formatDate } from "@/components/social/StylistFormat";
import { StylistAvatar, StylistStatusBadge } from "@/components/social/StylistStatus";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { FeatureDemoBadge } from "@/components/ui/feature-states";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { EmptyState, PageHeader, PageLoading } from "@/components/ui/page-states";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/context/ToastContext";
import { useApi } from "@/hooks/useApi";
import { errorMessage } from "@/lib/apiError";
import { formatMoney, itemLabel } from "@/lib/social/format";
import type { StylistItem, StylistProfile, StylistRequest } from "@/lib/social/types";
import { ArrowLeft, Briefcase, Check, Inbox, Pencil, Plus, Send, Trash2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";

const MAX_OUTFITS = 6;
const MIN_PRICE = 5;

interface ProfileResponse {
  profile: StylistProfile | null;
  platform_fee_rate: number;
}

interface DeskResponse {
  results: StylistRequest[];
  stats: { open: number; completed: number; earned_cents: number };
}

// --- Profile form (onboarding and editing) ---

function ProfileForm({ initial, feeRate, submitLabel, onSaved }: {
  initial: StylistProfile | null;
  feeRate: number;
  submitLabel: string;
  onSaved: (profile: StylistProfile) => void;
}) {
  const { apiJson } = useApi();
  const { showToast } = useToast();
  const [name, setName] = useState(initial?.name ?? "");
  const [headline, setHeadline] = useState(initial?.headline ?? "");
  const [bio, setBio] = useState(initial?.bio ?? "");
  const [specialties, setSpecialties] = useState((initial?.specialties ?? []).join(", "));
  const [price, setPrice] = useState(initial ? String(initial.price_cents / 100) : "40");
  const [saving, setSaving] = useState(false);

  const priceCents = Math.round(Number(price) * 100);
  const validPrice = Number.isFinite(priceCents) && priceCents >= MIN_PRICE * 100 && priceCents <= 100000;
  const fee = validPrice ? Math.round(priceCents * feeRate) : 0;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!name.trim() || !validPrice) return;
    setSaving(true);
    try {
      const data = await apiJson<ProfileResponse>("/social/stylist-profile", "PUT", {
        name: name.trim(),
        headline: headline.trim() || null,
        bio: bio.trim() || null,
        specialties: specialties.split(",").map((tag) => tag.trim()).filter(Boolean).slice(0, 8),
        price_cents: priceCents,
        active: initial?.active ?? true,
      });
      if (data.profile) onSaved(data.profile);
      showToast("Stylist profile saved");
    } catch (error) {
      showToast(errorMessage(error, "Couldn't save your profile."), { isError: true });
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="space-y-2">
          <Label htmlFor="stylist-name">Display name</Label>
          <Input id="stylist-name" required maxLength={80} value={name} onChange={(event) => setName(event.target.value)} />
        </div>
        <div className="space-y-2">
          <Label htmlFor="stylist-headline">Headline</Label>
          <Input id="stylist-headline" maxLength={120} placeholder="Capsule wardrobes for busy people" value={headline} onChange={(event) => setHeadline(event.target.value)} />
        </div>
      </div>
      <div className="space-y-2">
        <Label htmlFor="stylist-bio">About you</Label>
        <Textarea id="stylist-bio" maxLength={2000} value={bio} onChange={(event) => setBio(event.target.value)} placeholder="Your experience and how you work with clients" />
      </div>
      <div className="space-y-2">
        <Label htmlFor="stylist-specialties">Specialties</Label>
        <Input id="stylist-specialties" placeholder="Workwear, Colour analysis, Menswear" value={specialties} onChange={(event) => setSpecialties(event.target.value)} />
        <p className="text-xs text-muted-foreground">Separate with commas, up to 8.</p>
      </div>
      <div className="grid gap-4 sm:grid-cols-2 sm:items-end">
        <div className="space-y-2">
          <Label htmlFor="stylist-price">Price per review (USD)</Label>
          <Input
            id="stylist-price"
            type="number"
            inputMode="decimal"
            min={MIN_PRICE}
            max={1000}
            step="1"
            required
            aria-invalid={!validPrice}
            value={price}
            onChange={(event) => setPrice(event.target.value)}
          />
        </div>
        <div className="rounded-xl border bg-muted/30 px-4 py-2.5 text-sm" aria-live="polite">
          {validPrice ? (
            <>You receive <span className="font-semibold">{formatMoney(priceCents - fee)}</span> <span className="text-muted-foreground">after the {Math.round(feeRate * 100)}% platform fee ({formatMoney(fee)})</span></>
          ) : (
            <span className="text-destructive">Set a price between {formatMoney(MIN_PRICE * 100)} and {formatMoney(100000)}.</span>
          )}
        </div>
      </div>
      <div className="flex justify-end">
        <Button type="submit" disabled={saving || !name.trim() || !validPrice}>{saving ? "Saving..." : submitLabel}</Button>
      </div>
    </form>
  );
}

// --- Request detail with reply composer ---

interface DraftOutfit {
  name: string;
  itemIds: number[];
}

function ItemThumb({ item, active, onClick }: { item: StylistItem; active?: boolean; onClick?: () => void }) {
  const label = item.name || itemLabel(item.category);
  const body = (
    <>
      <img src={item.url} alt="" loading="lazy" className="h-full w-full object-contain" />
      {active && (
        <span className="absolute right-1 top-1 grid size-5 place-items-center rounded-full bg-indigo-500 text-white">
          <Check className="size-3" />
        </span>
      )}
    </>
  );
  if (!onClick) return <div className="relative aspect-square overflow-hidden rounded-lg bg-tile">{body}</div>;
  return (
    <button
      type="button"
      aria-pressed={!!active}
      aria-label={`${label}${active ? " (in outfit)" : ""}`}
      onClick={onClick}
      className={`relative aspect-square overflow-hidden rounded-lg bg-tile ring-2 transition ${active ? "ring-indigo-400" : "ring-transparent hover:ring-border"}`}
    >
      {body}
    </button>
  );
}

function RequestDetail({ request, onBack, onChanged }: {
  request: StylistRequest;
  onBack: () => void;
  onChanged: (request: StylistRequest) => void;
}) {
  const { apiJson } = useApi();
  const { showToast } = useToast();
  const [notes, setNotes] = useState("");
  const [outfits, setOutfits] = useState<DraftOutfit[]>([{ name: "Outfit 1", itemIds: [] }]);
  const [busy, setBusy] = useState(false);
  const itemsById = useMemo(() => new Map(request.items.map((item) => [item.id, item])), [request.items]);

  const start = async () => {
    setBusy(true);
    try {
      onChanged(await apiJson<StylistRequest>(`/social/desk/requests/${request.id}/start`, "POST"));
      showToast("Review started");
    } catch (error) {
      showToast(errorMessage(error), { isError: true });
    } finally {
      setBusy(false);
    }
  };

  const updateOutfit = (index: number, change: Partial<DraftOutfit>) =>
    setOutfits((current) => current.map((outfit, position) => (position === index ? { ...outfit, ...change } : outfit)));

  const toggleItem = (index: number, id: number) => {
    const outfit = outfits[index];
    updateOutfit(index, {
      itemIds: outfit.itemIds.includes(id) ? outfit.itemIds.filter((value) => value !== id) : [...outfit.itemIds, id],
    });
  };

  const send = async (event: FormEvent) => {
    event.preventDefault();
    if (!notes.trim()) return;
    const ready = outfits.filter((outfit) => outfit.itemIds.length > 0);
    setBusy(true);
    try {
      const updated = await apiJson<StylistRequest>(`/social/desk/requests/${request.id}/reply`, "POST", {
        notes: notes.trim(),
        outfits: ready.map((outfit, index) => ({ name: outfit.name.trim() || `Outfit ${index + 1}`, item_ids: outfit.itemIds })),
      });
      onChanged(updated);
      showToast("Reply sent to your client");
    } catch (error) {
      showToast(errorMessage(error, "Couldn't send the reply."), { isError: true });
    } finally {
      setBusy(false);
    }
  };

  const editable = request.status === "paid" || request.status === "in_review";

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-3">
        <Button variant="ghost" size="sm" onClick={onBack}><ArrowLeft /> All requests</Button>
        <h3 className="text-lg font-semibold">{request.client_label}</h3>
        <StylistStatusBadge status={request.status} />
        <span className="ml-auto text-sm text-muted-foreground">You earn {formatMoney(request.stylist_payout_cents, request.currency)}</span>
      </div>

      <section className="rounded-2xl border bg-card p-4 space-y-3">
        <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Client goals</p>
        <p className="text-sm whitespace-pre-line">{request.goals || "No goals given. Go with what you see."}</p>
        <p className="text-xs text-muted-foreground">Booked {formatDate(request.created_at)}</p>
      </section>

      <section>
        <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground mb-2">Shared items ({request.items.length})</p>
        <ul className="grid grid-cols-3 sm:grid-cols-5 lg:grid-cols-6 gap-3">
          {request.items.map((item) => (
            <li key={item.id}>
              <ItemThumb item={item} />
              <p className="mt-1 text-xs font-medium truncate">{item.name || itemLabel(item.category)}</p>
              <p className="text-[11px] text-muted-foreground truncate">{[itemLabel(item.category), item.color, item.brand].filter(Boolean).join(" · ")}</p>
            </li>
          ))}
        </ul>
      </section>

      {request.status === "paid" && (
        <div className="rounded-2xl border border-indigo-500/40 bg-indigo-500/10 p-4 flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm">Let your client know you're on it.</p>
          <Button disabled={busy} onClick={start}>Start review</Button>
        </div>
      )}

      {editable && (
        <form onSubmit={send} className="rounded-2xl border bg-card p-4 space-y-5">
          <h4 className="font-semibold">Your reply</h4>
          <div className="space-y-2">
            <Label htmlFor="reply-notes">Notes for your client</Label>
            <Textarea id="reply-notes" required rows={6} maxLength={5000} value={notes} onChange={(event) => setNotes(event.target.value)}
              placeholder="What works, what to try, and the gaps worth filling" />
          </div>

          <div className="space-y-4">
            {outfits.map((outfit, index) => (
              <fieldset key={index} className="rounded-xl border p-3 space-y-3">
                <legend className="sr-only">Outfit {index + 1}</legend>
                <div className="flex items-center gap-2">
                  <Input aria-label={`Outfit ${index + 1} name`} maxLength={80} value={outfit.name}
                    onChange={(event) => updateOutfit(index, { name: event.target.value })} />
                  <Button type="button" size="icon-sm" variant="ghost" aria-label={`Remove outfit ${index + 1}`}
                    onClick={() => setOutfits((current) => current.filter((_, position) => position !== index))}>
                    <Trash2 />
                  </Button>
                </div>
                <div className="grid grid-cols-5 sm:grid-cols-8 gap-1.5">
                  {request.items.map((item) => (
                    <ItemThumb key={item.id} item={item} active={outfit.itemIds.includes(item.id)} onClick={() => toggleItem(index, item.id)} />
                  ))}
                </div>
                {outfit.itemIds.length > 0 && (
                  <div className="max-w-56 rounded-lg border">
                    <OutfitCollage items={outfit.itemIds.map((id) => itemsById.get(id)).filter((item): item is StylistItem => !!item)} />
                  </div>
                )}
              </fieldset>
            ))}
            {outfits.length < MAX_OUTFITS && (
              <Button type="button" variant="secondary" size="sm"
                onClick={() => setOutfits((current) => [...current, { name: `Outfit ${current.length + 1}`, itemIds: [] }])}>
                <Plus /> Add outfit
              </Button>
            )}
            <p className="text-xs text-muted-foreground">Outfits can only use the items this client shared. Empty outfits aren't sent.</p>
          </div>

          <div className="flex justify-end">
            <Button type="submit" disabled={busy || !notes.trim()}><Send /> {busy ? "Sending..." : "Send reply"}</Button>
          </div>
        </form>
      )}

      {request.status === "completed" && (
        <section className="rounded-2xl border bg-card p-4 space-y-4">
          <div className="flex items-center justify-between">
            <h4 className="font-semibold">Your reply</h4>
            <span className="text-xs text-muted-foreground">Sent {formatDate(request.completed_at)}</span>
          </div>
          <p className="text-sm whitespace-pre-line">{request.notes}</p>
          {request.recommended_outfits.length > 0 && (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
              {request.recommended_outfits.map((outfit, index) => (
                <div key={index} className="rounded-xl border overflow-hidden">
                  <p className="px-3 py-2 text-sm font-medium">{outfit.name}</p>
                  <OutfitCollage items={outfit.items} showLabels />
                </div>
              ))}
            </div>
          )}
        </section>
      )}
    </div>
  );
}

// --- Page ---

export default function StylistDesk() {
  const { apiJson, isReady } = useApi();
  const { showToast } = useToast();
  const [searchParams, setSearchParams] = useSearchParams();
  const [profileData, setProfileData] = useState<ProfileResponse | null>(null);
  const [desk, setDesk] = useState<DeskResponse | null>(null);
  const [error, setError] = useState("");
  const [editing, setEditing] = useState(false);
  const [toggling, setToggling] = useState(false);
  const selectedId = Number(searchParams.get("request")) || null;

  const loadDesk = useCallback(async () => {
    setDesk(await apiJson<DeskResponse>("/social/desk/requests"));
  }, [apiJson]);

  const load = useCallback(async () => {
    try {
      const data = await apiJson<ProfileResponse>("/social/stylist-profile");
      setProfileData(data);
      if (data.profile) await loadDesk();
    } catch (err) {
      setError(errorMessage(err, "Couldn't load the stylist desk."));
    }
  }, [apiJson, loadDesk]);

  useEffect(() => {
    if (isReady) load();
  }, [isReady, load]);

  const select = (id: number | null) => {
    const next = new URLSearchParams(searchParams);
    if (id) next.set("request", String(id));
    else next.delete("request");
    setSearchParams(next);
  };

  const onProfileSaved = (profile: StylistProfile) => {
    setProfileData((current) => ({ platform_fee_rate: current?.platform_fee_rate ?? 0.2, profile }));
    setEditing(false);
    if (!desk) loadDesk().catch(() => setError("Couldn't load your requests."));
  };

  const toggleActive = async () => {
    const profile = profileData?.profile;
    if (!profile) return;
    setToggling(true);
    try {
      const data = await apiJson<ProfileResponse>("/social/stylist-profile", "PUT", {
        name: profile.name, headline: profile.headline, bio: profile.bio, specialties: profile.specialties,
        price_cents: profile.price_cents, active: !profile.active,
      });
      setProfileData(data);
      showToast(data.profile?.active ? "You're taking new clients" : "You're hidden from the marketplace");
    } catch (err) {
      showToast(errorMessage(err), { isError: true });
    } finally {
      setToggling(false);
    }
  };

  const onRequestChanged = (request: StylistRequest) => {
    setDesk((current) => {
      if (!current) return current;
      const results = current.results.map((entry) => (entry.id === request.id ? request : entry));
      const completed = results.filter((entry) => entry.status === "completed");
      return {
        results,
        stats: {
          open: results.filter((entry) => entry.status === "paid" || entry.status === "in_review").length,
          completed: completed.length,
          earned_cents: completed.reduce((sum, entry) => sum + entry.stylist_payout_cents, 0),
        },
      };
    });
  };

  const header = (
    <PageHeader title="Stylist desk" description="Review client wardrobes and send notes and outfits built from their own clothes.">
      <FeatureDemoBadge feature="stylists" />
    </PageHeader>
  );

  if (error) {
    return (
      <div>
        {header}
        <EmptyState icon={Briefcase} title="Something went wrong" description={error}>
          <Button variant="secondary" onClick={() => { setError(""); load(); }}>Try again</Button>
        </EmptyState>
      </div>
    );
  }

  if (!profileData) return <div>{header}<PageLoading /></div>;

  const feeRate = profileData.platform_fee_rate;
  const profile = profileData.profile;

  if (!profile) {
    return (
      <div className="pb-10">
        {header}
        <div className="grid gap-6 lg:grid-cols-[1fr_20rem]">
          <section className="rounded-2xl border bg-card p-5 md:p-6">
            <h3 className="text-lg font-semibold mb-1">Become a stylist</h3>
            <p className="text-sm text-muted-foreground mb-5">Set up your profile to appear on the marketplace and get booked for wardrobe reviews.</p>
            <ProfileForm initial={null} feeRate={feeRate} submitLabel="Create stylist profile" onSaved={onProfileSaved} />
          </section>
          <aside className="rounded-2xl border bg-card p-5 space-y-3 text-sm h-fit">
            <h4 className="font-semibold">How it works</h4>
            <ol className="list-decimal pl-5 space-y-2 text-muted-foreground">
              <li>Clients choose the items they want reviewed and pay upfront.</li>
              <li>You see only those items, never the rest of their wardrobe, and clients stay anonymous.</li>
              <li>Send notes and outfits built from their clothes. You keep {Math.round((1 - feeRate) * 100)}% of the price.</li>
            </ol>
            <Link to="/stylists" className="inline-block text-brand hover:text-brand-soft">Back to the marketplace</Link>
          </aside>
        </div>
      </div>
    );
  }

  const selected = desk?.results.find((request) => request.id === selectedId) ?? null;

  return (
    <div className="pb-10">
      {header}

      <section className="rounded-2xl border bg-card p-4 flex flex-wrap items-center gap-4 mb-6">
        <StylistAvatar name={profile.name} url={profile.avatar_url} size="size-12" />
        <div className="min-w-0 grow">
          <div className="flex flex-wrap items-center gap-2">
            <p className="font-semibold">{profile.name}</p>
            <Badge variant={profile.active ? "success" : "outline"}>{profile.active ? "Taking clients" : "Paused"}</Badge>
          </div>
          <p className="text-sm text-muted-foreground truncate">{profile.headline || "No headline yet"} · {formatMoney(profile.price_cents, profile.currency)} per review</p>
        </div>
        <div className="flex gap-2">
          <Button variant="secondary" size="sm" disabled={toggling} onClick={toggleActive} aria-pressed={profile.active}>
            {profile.active ? "Pause bookings" : "Resume bookings"}
          </Button>
          <Button variant="outline" size="sm" onClick={() => setEditing(true)}><Pencil /> Edit profile</Button>
        </div>
      </section>

      <div className="grid grid-cols-3 gap-3 mb-6">
        {[
          { label: "Open requests", value: desk ? String(desk.stats.open) : "–" },
          { label: "Completed", value: desk ? String(desk.stats.completed) : "–" },
          { label: "Earned", value: desk ? formatMoney(desk.stats.earned_cents) : "–" },
        ].map((stat) => (
          <div key={stat.label} className="rounded-2xl border bg-card p-4">
            <p className="text-xs text-muted-foreground">{stat.label}</p>
            <p className="text-xl md:text-2xl font-bold mt-1 tabular-nums">{stat.value}</p>
          </div>
        ))}
      </div>

      {!desk ? (
        <PageLoading />
      ) : selected ? (
        <RequestDetail key={selected.id} request={selected} onBack={() => select(null)} onChanged={onRequestChanged} />
      ) : desk.results.length === 0 ? (
        <EmptyState icon={Inbox} title="No requests yet" description="Paid requests from clients will show up here." />
      ) : (
        <section aria-labelledby="queue-heading">
          <h3 id="queue-heading" className="text-lg font-semibold mb-3">Requests</h3>
          {selectedId && <p className="text-sm text-muted-foreground mb-3">That request isn't available.</p>}
          <ul className="space-y-2">
            {desk.results.map((request) => (
              <li key={request.id}>
                <button
                  type="button"
                  onClick={() => select(request.id)}
                  className="w-full rounded-2xl border bg-card p-4 text-left hover:bg-accent/30 flex flex-wrap items-center gap-3"
                >
                  <div className="min-w-0 grow">
                    <p className="font-medium">{request.client_label}</p>
                    <p className="text-sm text-muted-foreground line-clamp-1">{request.goals || "No goals given"}</p>
                  </div>
                  <span className="text-xs text-muted-foreground">{request.item_count} items · {formatDate(request.created_at)}</span>
                  <StylistStatusBadge status={request.status} />
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      <Dialog open={editing} onOpenChange={setEditing}>
        <DialogContent className="max-w-2xl max-h-[90vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle>Edit stylist profile</DialogTitle>
            <DialogDescription>Clients see this on the marketplace.</DialogDescription>
          </DialogHeader>
          <ProfileForm initial={profile} feeRate={feeRate} submitLabel="Save changes" onSaved={onProfileSaved} />
          <DialogFooter className="mt-2" />
        </DialogContent>
      </Dialog>
    </div>
  );
}
