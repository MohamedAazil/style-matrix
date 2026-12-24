import { ConfirmDialog } from "@/components/daily/ConfirmDialog";
import { CardSkeleton, LoadError } from "@/components/daily/LoadError";
import { ActivityList, DayPlanList, PackProgress, TripStatTiles } from "@/components/daily/TripPieces";
import { ForecastStrip } from "@/components/daily/WeatherBits";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { FeatureDemoBadge } from "@/components/ui/feature-states";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { EmptyState, PageHeader } from "@/components/ui/page-states";
import { useToast } from "@/context/ToastContext";
import { useApi } from "@/hooks/useApi";
import { ApiError, errorMessage } from "@/lib/apiError";
import { useApiDelete } from "@/lib/daily/api";
import { capitalize, dateRange, localDateKey, parseDate, plural } from "@/lib/daily/format";
import { TRIP_ACTIVITIES, type PackingItem, type Trip, type TripSummary } from "@/lib/daily/types";
import { useResource } from "@/lib/daily/useResource";
import { getCategoryName } from "@/lib/categories";
import { cn } from "@/lib/utils";
import {
  ArrowLeft, CalendarDays, Check, Copy, Info, Layers, Link2, Link2Off, Loader2, Luggage, MapPin, Plane, Plus,
  RefreshCw, Share2, Trash2, X,
} from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

const MAX_TRIP_DAYS = 30;

function addDays(key: string, days: number) {
  const date = parseDate(key);
  date.setDate(date.getDate() + days);
  return localDateKey(date);
}

function NewTripDialog({ open, onOpenChange, onCreated }: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCreated: (trip: Trip) => void;
}) {
  const today = localDateKey(new Date());
  const [destination, setDestination] = useState("");
  const [start, setStart] = useState(() => addDays(today, 7));
  const [end, setEnd] = useState(() => addDays(today, 10));
  const [activities, setActivities] = useState<string[]>(["sightseeing"]);
  const [custom, setCustom] = useState("");
  const [saving, setSaving] = useState(false);
  const { apiJson } = useApi();
  const { showToast } = useToast();

  const toggle = (activity: string) =>
    setActivities((current) => (current.includes(activity) ? current.filter((value) => value !== activity) : [...current, activity]));

  const addCustom = () => {
    const value = custom.trim().toLowerCase();
    if (value && !activities.includes(value)) setActivities((current) => [...current, value]);
    setCustom("");
  };

  const length = Math.round((parseDate(end).getTime() - parseDate(start).getTime()) / 86400000) + 1;
  const invalidRange = end < start;
  const tooLong = length > MAX_TRIP_DAYS;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!destination.trim() || invalidRange || tooLong) return;
    setSaving(true);
    try {
      const trip = await apiJson<Trip>("/daily/trips", "POST", {
        destination: destination.trim(),
        start_date: start,
        end_date: end,
        activities,
      });
      onCreated(trip);
      onOpenChange(false);
      setDestination("");
    } catch (error) {
      // Plan limits open the upgrade prompt on their own
      if (!(error instanceof ApiError && error.upgrade)) {
        showToast(errorMessage(error, "Couldn't plan that trip."), { isError: true });
      }
    } finally {
      setSaving(false);
    }
  };

  const extraActivities = activities.filter((value) => !(TRIP_ACTIVITIES as readonly string[]).includes(value));

  return (
    <Dialog open={open} onOpenChange={(next) => !saving && onOpenChange(next)}>
      <DialogContent className="max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Plan a trip</DialogTitle>
          <DialogDescription>We'll check the forecast and pack a capsule that mixes and matches.</DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="space-y-4">
          <div className="space-y-2">
            <Label htmlFor="trip-destination">Where to?</Label>
            <div className="relative">
              <MapPin className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
              <Input id="trip-destination" value={destination} onChange={(e) => setDestination(e.target.value)} placeholder="e.g. Lisbon" maxLength={120} className="pl-9" required autoFocus />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-2">
              <Label htmlFor="trip-start">From</Label>
              <Input
                id="trip-start"
                type="date"
                value={start}
                min={today}
                onChange={(e) => {
                  const value = e.target.value;
                  setStart(value);
                  if (value && end < value) setEnd(value);
                }}
                required
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="trip-end">To</Label>
              <Input id="trip-end" type="date" value={end} min={start} onChange={(e) => setEnd(e.target.value)} required aria-invalid={invalidRange || tooLong} />
            </div>
          </div>
          <p className={cn("text-xs", invalidRange || tooLong ? "text-danger" : "text-muted-foreground")}>
            {invalidRange ? "The trip has to end after it starts." : tooLong ? `Trips can be up to ${MAX_TRIP_DAYS} days.` : plural(length, "day")}
          </p>
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium mb-2">What will you do?</legend>
            <div className="flex flex-wrap gap-2">
              {[...TRIP_ACTIVITIES, ...extraActivities].map((activity) => {
                const selected = activities.includes(activity);
                return (
                  <button
                    key={activity}
                    type="button"
                    aria-pressed={selected}
                    onClick={() => toggle(activity)}
                    className={cn(
                      "inline-flex items-center gap-1 rounded-full border px-3 py-1 text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                      selected ? "border-indigo-400 bg-indigo-500/20 text-brand-soft" : "text-muted-foreground hover:bg-accent",
                    )}
                  >
                    {selected && <Check className="size-3.5" />}
                    {capitalize(activity)}
                  </button>
                );
              })}
            </div>
            <div className="flex gap-2 pt-1">
              <Input
                aria-label="Add another activity"
                value={custom}
                onChange={(e) => setCustom(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    addCustom();
                  }
                }}
                placeholder="Something else?"
                maxLength={40}
              />
              <Button type="button" variant="secondary" onClick={addCustom} disabled={!custom.trim()}>Add</Button>
            </div>
          </fieldset>
          <DialogFooter>
            <Button type="button" variant="ghost" onClick={() => onOpenChange(false)} disabled={saving}>Cancel</Button>
            <Button type="submit" disabled={saving || !destination.trim() || invalidRange || tooLong}>
              {saving ? <><Loader2 className="animate-spin" /> Packing...</> : <><Plane /> Plan trip</>}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function TripCard({ trip }: { trip: TripSummary }) {
  const covers = trip.cover_urls.slice(0, 4);
  const past = trip.end_date < localDateKey(new Date());
  return (
    <Link
      to={`/trips?id=${trip.id}`}
      className={cn(
        "group flex flex-col overflow-hidden rounded-2xl border bg-card transition-colors hover:border-indigo-400/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
        past && "opacity-70",
      )}
    >
      <div className="relative grid aspect-[2/1] grid-cols-4 gap-0.5 hero-surface">
        {covers.length > 0 ? (
          covers.map((url, index) => (
            <img key={`${url}-${index}`} src={url} alt="" loading="lazy" className="size-full bg-tile object-contain" />
          ))
        ) : (
          <div className="col-span-4 grid place-items-center"><Luggage className="size-10 text-brand-soft/60" /></div>
        )}
        {trip.shared && (
          <Badge variant="secondary" className="absolute right-2 top-2"><Link2 /> Shared</Badge>
        )}
      </div>
      <div className="flex grow flex-col p-4">
        <p className="font-semibold group-hover:text-brand-soft">{trip.destination}</p>
        <p className="mt-0.5 flex items-center gap-1 text-xs text-muted-foreground">
          <CalendarDays className="size-3.5" /> {dateRange(trip.start_date, trip.end_date)} · {plural(trip.days, "day")}
        </p>
        <div className="mt-1"><ActivityList activities={trip.activities} /></div>
        <PackProgress packed={trip.packed} total={trip.total} className="mt-auto pt-4" />
      </div>
    </Link>
  );
}

function TripList({ onNew }: { onNew: () => void }) {
  const list = useResource<{ trips: TripSummary[] }>("/daily/trips");

  if (list.error) return <LoadError icon={Luggage} title="Couldn't load your trips" error={list.error} onRetry={list.retry} />;
  if (list.loading || !list.data) {
    return (
      <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
        {Array.from({ length: 3 }, (_, index) => <div key={index} className="h-64 rounded-2xl border skeleton" />)}
      </div>
    );
  }
  const trips = [...list.data.trips].sort((a, b) => a.start_date.localeCompare(b.start_date));
  if (trips.length === 0) {
    return (
      <EmptyState icon={Luggage} title="No trips yet" description="Tell us where and when, and we'll pack a small capsule that covers every day.">
        <Button onClick={onNew}><Plus /> Plan your first trip</Button>
      </EmptyState>
    );
  }
  const today = localDateKey(new Date());
  const upcoming = trips.filter((trip) => trip.end_date >= today);
  const past = trips.filter((trip) => trip.end_date < today).reverse();
  return (
    <div className="space-y-8">
      {[{ label: "Upcoming", items: upcoming }, { label: "Past trips", items: past }]
        .filter((group) => group.items.length > 0)
        .map((group) => (
          <section key={group.label} aria-label={group.label}>
            <h3 className="mb-3 text-sm font-semibold">{group.label}</h3>
            <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
              {group.items.map((trip) => <TripCard key={trip.id} trip={trip} />)}
            </div>
          </section>
        ))}
    </div>
  );
}

function PackingChecklist({ trip, onChange }: { trip: Trip; onChange: (update: (trip: Trip) => Trip) => void }) {
  const [label, setLabel] = useState("");
  const [adding, setAdding] = useState(false);
  const { apiJson } = useApi();
  const apiDelete = useApiDelete();
  const { showToast } = useToast();

  const setItems = (update: (items: PackingItem[]) => PackingItem[]) =>
    onChange((current) => {
      const items = update(current.packing_items);
      const packed = items.filter((item) => item.packed).length;
      return { ...current, packing_items: items, stats: { ...current.stats, packed, total: items.length } };
    });

  const toggle = async (item: PackingItem) => {
    const packed = !item.packed;
    setItems((items) => items.map((line) => (line.id === item.id ? { ...line, packed } : line)));
    try {
      await apiJson(`/daily/trips/${trip.id}/packing/${item.id}`, "PATCH", { packed });
    } catch (error) {
      setItems((items) => items.map((line) => (line.id === item.id ? { ...line, packed: !packed } : line)));
      showToast(errorMessage(error, "Couldn't update the checklist."), { isError: true });
    }
  };

  const add = async (event: FormEvent) => {
    event.preventDefault();
    const text = label.trim();
    if (!text) return;
    setAdding(true);
    try {
      const created = await apiJson<PackingItem>(`/daily/trips/${trip.id}/packing`, "POST", { label: text });
      setItems((items) => [...items, created]);
      setLabel("");
    } catch (error) {
      showToast(errorMessage(error, "Couldn't add that."), { isError: true });
    } finally {
      setAdding(false);
    }
  };

  const remove = async (item: PackingItem) => {
    const snapshot = trip.packing_items;
    setItems((items) => items.filter((line) => line.id !== item.id));
    try {
      await apiDelete(`/daily/trips/${trip.id}/packing/${item.id}`);
    } catch (error) {
      setItems(() => snapshot);
      showToast(errorMessage(error, "Couldn't remove that."), { isError: true });
    }
  };

  const items = [...trip.packing_items].sort((a, b) => Number(a.packed) - Number(b.packed) || a.position - b.position);

  return (
    <div className="rounded-2xl border bg-card p-4">
      <PackProgress packed={trip.stats.packed} total={trip.stats.total} className="mb-4" />
      {items.length === 0 ? (
        <p className="text-sm text-muted-foreground mb-3">Nothing on the list yet.</p>
      ) : (
        <ul className="divide-y -mx-1">
          {items.map((item) => (
            <li key={item.id} className="group flex items-center gap-3 px-1 py-2">
              <input
                id={`pack-${item.id}`}
                type="checkbox"
                checked={item.packed}
                onChange={() => toggle(item)}
                className="size-4 shrink-0 accent-emerald-500 cursor-pointer"
              />
              {item.image_url ? (
                <img src={item.image_url} alt="" loading="lazy" className="size-9 shrink-0 rounded-md bg-tile object-contain" />
              ) : (
                <span className="grid size-9 shrink-0 place-items-center rounded-md bg-muted"><Layers className="size-4 text-muted-foreground" /></span>
              )}
              <label htmlFor={`pack-${item.id}`} className={cn("min-w-0 grow cursor-pointer text-sm", item.packed && "text-muted-foreground line-through")}>
                {item.label}
                {item.category && !item.label.toLowerCase().includes(getCategoryName(item.category).toLowerCase()) && (
                  <span className="block text-xs text-muted-foreground no-underline">{getCategoryName(item.category)}</span>
                )}
              </label>
              <Button
                size="icon-xs"
                variant="ghost"
                onClick={() => remove(item)}
                aria-label={`Remove ${item.label}`}
                className="text-muted-foreground sm:opacity-0 sm:group-hover:opacity-100 focus-visible:opacity-100"
              >
                <X />
              </Button>
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={add} className="mt-3 flex gap-2">
        <Input aria-label="Add something to pack" value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Add an item, e.g. Phone charger" maxLength={120} />
        <Button type="submit" variant="secondary" disabled={adding || !label.trim()}><Plus /> Add</Button>
      </form>
    </div>
  );
}

function ShareDialog({ trip, open, onOpenChange, onChange }: {
  trip: Trip;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onChange: (update: (trip: Trip) => Trip) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const { apiJson } = useApi();
  const apiDelete = useApiDelete();
  const { showToast } = useToast();

  const create = async () => {
    setBusy(true);
    try {
      const { share_url } = await apiJson<{ share_url: string; token: string }>(`/daily/trips/${trip.id}/share`, "POST");
      onChange((current) => ({ ...current, share_url }));
    } catch (error) {
      showToast(errorMessage(error, "Couldn't create a share link."), { isError: true });
    } finally {
      setBusy(false);
    }
  };

  const revoke = async () => {
    setBusy(true);
    try {
      await apiDelete(`/daily/trips/${trip.id}/share`);
      onChange((current) => ({ ...current, share_url: null }));
      showToast("Link turned off. Anyone who had it can no longer open it.");
    } catch (error) {
      showToast(errorMessage(error, "Couldn't turn off the link."), { isError: true });
    } finally {
      setBusy(false);
    }
  };

  const copy = async () => {
    if (!trip.share_url) return;
    try {
      await navigator.clipboard.writeText(trip.share_url);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      showToast("Couldn't copy. Select the link and copy it instead.", { isError: true });
    }
  };

  const nativeShare = async () => {
    if (!trip.share_url) return;
    try {
      await navigator.share({ title: `Packing list: ${trip.destination}`, url: trip.share_url });
    } catch {
      // Closing the share sheet is not an error worth reporting
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Share packing list</DialogTitle>
          <DialogDescription>Anyone with the link can see the plan and the checklist. They can't change anything.</DialogDescription>
        </DialogHeader>
        {trip.share_url ? (
          <div className="space-y-3">
            <div className="flex gap-2">
              <Input readOnly value={trip.share_url} aria-label="Share link" onFocus={(e) => e.currentTarget.select()} />
              <Button onClick={copy} variant="secondary" aria-label="Copy link">{copied ? <Check /> : <Copy />} {copied ? "Copied" : "Copy"}</Button>
            </div>
            {"share" in navigator && (
              <Button variant="outline" className="w-full" onClick={nativeShare}><Share2 /> Share...</Button>
            )}
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">No link yet.</p>
        )}
        <DialogFooter>
          {trip.share_url ? (
            <Button variant="ghost" onClick={revoke} disabled={busy} className="text-danger"><Link2Off /> Turn off link</Button>
          ) : (
            <Button onClick={create} disabled={busy}>{busy ? <Loader2 className="animate-spin" /> : <Link2 />} Create link</Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function TripDetail({ id }: { id: number }) {
  const trip = useResource<Trip>(`/daily/trips/${id}`);
  const { apiJson } = useApi();
  const apiDelete = useApiDelete();
  const { showToast } = useToast();
  const navigate = useNavigate();
  const [regenerating, setRegenerating] = useState(false);
  const [shareOpen, setShareOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);

  const back = (
    <Button variant="ghost" size="sm" asChild className="mb-3 -ml-2">
      <Link to="/trips"><ArrowLeft /> All trips</Link>
    </Button>
  );

  if (trip.error) {
    return (
      <div>
        {back}
        <LoadError icon={Luggage} title="Couldn't open this trip" error={trip.error} onRetry={trip.retry} />
      </div>
    );
  }
  if (trip.loading || !trip.data) {
    return (
      <div>
        {back}
        <div className="h-20 rounded-2xl skeleton mb-4" />
        <CardSkeleton rows={3} className="h-32" />
      </div>
    );
  }

  const data = trip.data;

  const regenerate = async () => {
    setRegenerating(true);
    try {
      const updated = await apiJson<Trip>(`/daily/trips/${id}/regenerate`, "POST");
      trip.setData(() => updated);
      showToast("Fresh forecast and capsule ready. Your own checklist lines were kept.");
    } catch (error) {
      showToast(errorMessage(error, "Couldn't regenerate this trip."), { isError: true });
    } finally {
      setRegenerating(false);
    }
  };

  const remove = async () => {
    try {
      await apiDelete(`/daily/trips/${id}`);
      showToast("Trip deleted.");
      navigate("/trips", { replace: true });
    } catch (error) {
      showToast(errorMessage(error, "Couldn't delete this trip."), { isError: true });
    }
  };

  return (
    <div className="pb-8">
      {back}
      <section className="relative overflow-hidden rounded-3xl border hero-surface p-5 md:p-6 mb-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <h2 className="text-2xl md:text-3xl font-bold tracking-tight">{data.destination}</h2>
            <p className="mt-1 flex flex-wrap items-center gap-x-2 text-sm text-muted-foreground">
              {data.country && <span>{data.country} ·</span>}
              <span>{dateRange(data.start_date, data.end_date)}</span>
              <span>· {plural(data.days, "day")}</span>
            </p>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {data.activities.map((activity) => <Badge key={activity} variant="secondary">{capitalize(activity)}</Badge>)}
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="secondary" onClick={() => setShareOpen(true)}>
              <Share2 /> {data.share_url ? "Shared" : "Share"}
            </Button>
            <Button size="sm" variant="secondary" onClick={regenerate} disabled={regenerating}>
              <RefreshCw className={regenerating ? "animate-spin" : undefined} /> {regenerating ? "Repacking..." : "Regenerate"}
            </Button>
            <Button size="icon-sm" variant="ghost" onClick={() => setDeleteOpen(true)} aria-label="Delete trip" className="text-muted-foreground">
              <Trash2 />
            </Button>
          </div>
        </div>
      </section>

      <div className="space-y-8">
        <section aria-labelledby="trip-forecast">
          <h3 id="trip-forecast" className="mb-3 text-sm font-semibold">Forecast</h3>
          {data.forecast.length > 0 ? <ForecastStrip forecast={data.forecast} /> : null}
          {data.forecast_note && (
            <p className="mt-2 flex items-center gap-1.5 text-xs text-muted-foreground"><Info className="size-3.5" /> {data.forecast_note}</p>
          )}
          {data.forecast.length === 0 && !data.forecast_note && (
            <p className="text-sm text-muted-foreground">The forecast appears about two weeks before you leave.</p>
          )}
        </section>

        <section aria-labelledby="trip-capsule">
          <h3 id="trip-capsule" className="mb-3 text-sm font-semibold">Your capsule</h3>
          <TripStatTiles stats={data.stats} />
          {data.capsule.length > 0 ? (
            <ul className="mt-4 grid grid-cols-3 sm:grid-cols-4 lg:grid-cols-6 gap-2">
              {data.capsule.map((item) => (
                <li key={item.id} className="overflow-hidden rounded-xl border bg-card">
                  <img src={item.url} alt={item.name || getCategoryName(item.category)} loading="lazy" className="aspect-square w-full bg-tile object-contain" />
                  <p className="truncate px-2 py-1.5 text-xs">{item.name || getCategoryName(item.category)}</p>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState icon={Layers} title="No capsule yet" description="Add more clothes to your wardrobe, then regenerate the trip.">
              <Button variant="secondary" asChild><Link to="/upload">Add clothes</Link></Button>
            </EmptyState>
          )}
        </section>

        <div className="grid lg:grid-cols-2 gap-8">
          <section aria-labelledby="trip-days">
            <h3 id="trip-days" className="mb-3 text-sm font-semibold">Day by day</h3>
            <DayPlanList plans={data.day_plans} />
          </section>
          <section aria-labelledby="trip-packing">
            <h3 id="trip-packing" className="mb-3 text-sm font-semibold">Packing list</h3>
            <PackingChecklist trip={data} onChange={trip.setData} />
          </section>
        </div>
      </div>

      <ShareDialog trip={data} open={shareOpen} onOpenChange={setShareOpen} onChange={trip.setData} />
      <ConfirmDialog
        open={deleteOpen}
        onOpenChange={setDeleteOpen}
        title={`Delete the ${data.destination} trip?`}
        description="The plan, packing list and any share link will be removed. Your clothes stay in your wardrobe."
        confirmLabel="Delete trip"
        onConfirm={remove}
      />
    </div>
  );
}

export default function Trips() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const [newOpen, setNewOpen] = useState(false);
  const id = Number(params.get("id"));

  const dialog = (
    <NewTripDialog
      open={newOpen}
      onOpenChange={setNewOpen}
      onCreated={(trip) => navigate(`/trips?id=${trip.id}`)}
    />
  );

  if (Number.isInteger(id) && id > 0) {
    return (
      <div className="max-w-5xl">
        <TripDetail key={id} id={id} />
        {dialog}
      </div>
    );
  }

  return (
    <div className="max-w-5xl pb-8">
      <PageHeader title="Trips" description="Pack a capsule that mixes and matches for every day away.">
        <div className="flex items-center gap-2">
          <FeatureDemoBadge feature="trips" />
          <Button size="sm" onClick={() => setNewOpen(true)}><Plus /> New trip</Button>
        </div>
      </PageHeader>
      <TripList onNew={() => setNewOpen(true)} />
      {dialog}
    </div>
  );
}
