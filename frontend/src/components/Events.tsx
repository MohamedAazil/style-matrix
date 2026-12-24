import { ConfirmDialog } from "@/components/daily/ConfirmDialog";
import { CardSkeleton, LoadError } from "@/components/daily/LoadError";
import { OutfitStrip } from "@/components/daily/OutfitStrip";
import ItemPicker from "@/components/social/ItemPicker";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { DemoBadge, FeatureDemoBadge } from "@/components/ui/feature-states";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { EmptyState, PageHeader } from "@/components/ui/page-states";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/context/ToastContext";
import { useApi } from "@/hooks/useApi";
import { ApiError, errorMessage } from "@/lib/apiError";
import { useApiDelete } from "@/lib/daily/api";
import { capitalize, dayLabel, eventDateKey, eventTime, localDateKey, relativeTime } from "@/lib/daily/format";
import {
  DRESS_CODES, OCCASIONS, PROVIDER_NAMES,
  type CalendarConnection, type CalendarEvent, type CalendarProvider, type ConnectionsResponse,
} from "@/lib/daily/types";
import { useResource } from "@/lib/daily/useResource";
import {
  CalendarCheck, CalendarClock, CalendarPlus, Check, Link2, Loader2, MapPin, MoreHorizontal, Pencil, Plus,
  RefreshCw, Repeat, Shirt, Sparkles, Trash2, Unlink, Wand2,
} from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

const DAYS = 14;
const EVENTS_PATH = `/daily/events?days=${DAYS}`;

interface EventsResponse {
  events: CalendarEvent[];
}

const sortEvents = (events: CalendarEvent[]) =>
  [...events].sort((a, b) => new Date(a.starts_at).getTime() - new Date(b.starts_at).getTime());

const PROVIDER_ACCENTS: Record<CalendarProvider, string> = {
  google: "from-sky-500/30 to-emerald-500/20",
  outlook: "from-blue-600/30 to-indigo-500/20",
};

function ConnectionCard({ provider, connection, demo, busy, onConnect, onDisconnect }: {
  provider: CalendarProvider;
  connection: CalendarConnection | undefined;
  demo: boolean;
  busy: boolean;
  onConnect: () => void;
  onDisconnect: () => void;
}) {
  return (
    <div className="relative overflow-hidden rounded-2xl border bg-card p-4">
      <div className={`pointer-events-none absolute inset-0 bg-linear-to-br opacity-40 ${PROVIDER_ACCENTS[provider]}`} />
      <div className="relative flex items-start gap-3">
        <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-background/70 border">
          <CalendarClock className="size-5 text-brand-soft" />
        </span>
        <div className="min-w-0 grow">
          <div className="flex flex-wrap items-center gap-2">
            <p className="font-semibold">{PROVIDER_NAMES[provider]}</p>
            {connection && <Badge variant="success"><Check /> Connected</Badge>}
            {demo && <DemoBadge label="Demo" />}
          </div>
          {connection ? (
            <p className="text-xs text-muted-foreground mt-1 truncate">
              {connection.account_email ?? "Connected account"} · {connection.event_count} events
              {connection.last_synced_at && ` · synced ${relativeTime(connection.last_synced_at).toLowerCase()}`}
            </p>
          ) : (
            <p className="text-xs text-muted-foreground mt-1">Read-only access to upcoming events.</p>
          )}
        </div>
      </div>
      <div className="relative mt-4">
        {connection ? (
          <Button size="sm" variant="ghost" onClick={onDisconnect} disabled={busy}>
            <Unlink /> Disconnect
          </Button>
        ) : (
          <Button size="sm" onClick={onConnect} disabled={busy}>
            {busy ? <Loader2 className="animate-spin" /> : <Link2 />} Connect
          </Button>
        )}
      </div>
    </div>
  );
}

const emptyForm = () => ({
  title: "",
  date: localDateKey(new Date()),
  start: "18:00",
  end: "",
  allDay: false,
  location: "",
  description: "",
});

function AddEventDialog({ open, onOpenChange, onCreated }: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCreated: (event: CalendarEvent) => void;
}) {
  const [form, setForm] = useState(emptyForm);
  const [saving, setSaving] = useState(false);
  const { apiJson } = useApi();
  const { showToast } = useToast();

  const update = (patch: Partial<ReturnType<typeof emptyForm>>) => setForm((current) => ({ ...current, ...patch }));

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!form.title.trim()) return;
    const startsAt = new Date(`${form.date}T${form.allDay ? "00:00" : form.start}`);
    const endsAt = !form.allDay && form.end ? new Date(`${form.date}T${form.end}`) : null;
    if (endsAt && endsAt <= startsAt) {
      showToast("The end time must be after the start.", { isError: true });
      return;
    }
    setSaving(true);
    try {
      const created = await apiJson<CalendarEvent>("/daily/events", "POST", {
        title: form.title.trim(),
        starts_at: startsAt.toISOString(),
        ends_at: endsAt?.toISOString() ?? null,
        all_day: form.allDay,
        location: form.location.trim() || null,
        description: form.description.trim() || null,
      });
      onCreated(created);
      setForm(emptyForm());
      onOpenChange(false);
      showToast(created.occasion ? `Added. Looks like a ${created.occasion} event.` : "Event added.");
    } catch (error) {
      showToast(errorMessage(error, "Couldn't add that event."), { isError: true });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent side="center" className="max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Add an event</DialogTitle>
          <DialogDescription>We'll work out the occasion and plan an outfit for it.</DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="space-y-4">
          <div className="space-y-2">
            <Label htmlFor="event-title">What's happening?</Label>
            <Input id="event-title" value={form.title} onChange={(e) => update({ title: e.target.value })} maxLength={200} placeholder="e.g. Dinner at Lucia's" required autoFocus />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-2 col-span-2 sm:col-span-1">
              <Label htmlFor="event-date">Date</Label>
              <Input id="event-date" type="date" value={form.date} onChange={(e) => update({ date: e.target.value })} required />
            </div>
            <label className="col-span-2 sm:col-span-1 flex items-center gap-2 text-sm cursor-pointer sm:mt-7">
              <input type="checkbox" checked={form.allDay} onChange={(e) => update({ allDay: e.target.checked })} className="size-4 accent-indigo-500" />
              All day
            </label>
            {!form.allDay && (
              <>
                <div className="space-y-2">
                  <Label htmlFor="event-start">Starts</Label>
                  <Input id="event-start" type="time" value={form.start} onChange={(e) => update({ start: e.target.value })} required />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="event-end">Ends <span className="text-muted-foreground font-normal">(optional)</span></Label>
                  <Input id="event-end" type="time" value={form.end} onChange={(e) => update({ end: e.target.value })} />
                </div>
              </>
            )}
          </div>
          <div className="space-y-2">
            <Label htmlFor="event-location">Location <span className="text-muted-foreground font-normal">(optional)</span></Label>
            <Input id="event-location" value={form.location} onChange={(e) => update({ location: e.target.value })} maxLength={200} />
          </div>
          <div className="space-y-2">
            <Label htmlFor="event-description">Notes <span className="text-muted-foreground font-normal">(optional)</span></Label>
            <Textarea id="event-description" value={form.description} onChange={(e) => update({ description: e.target.value })} maxLength={2000} placeholder="Dress code, who's going..." />
          </div>
          <DialogFooter>
            <Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button>
            <Button type="submit" disabled={saving || !form.title.trim()}>{saving ? "Adding..." : "Add event"}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function EditOccasionDialog({ event, onOpenChange, onSaved }: {
  event: CalendarEvent | null;
  onOpenChange: (open: boolean) => void;
  onSaved: (event: CalendarEvent) => void;
}) {
  const [occasion, setOccasion] = useState("");
  const [dressCode, setDressCode] = useState("");
  const [saving, setSaving] = useState(false);
  const [lastId, setLastId] = useState<number | null>(null);
  const { apiJson } = useApi();
  const { showToast } = useToast();

  // Reset the fields whenever a different event is opened
  if (event && event.id !== lastId) {
    setLastId(event.id);
    setOccasion(event.occasion ?? "");
    setDressCode(event.dress_code ?? "");
  }

  const save = async (formEvent: FormEvent) => {
    formEvent.preventDefault();
    if (!event) return;
    setSaving(true);
    try {
      const updated = await apiJson<CalendarEvent>(`/daily/events/${event.id}`, "PATCH", {
        occasion: occasion || null,
        dress_code: dressCode || null,
      });
      onSaved(updated);
      onOpenChange(false);
    } catch (error) {
      showToast(errorMessage(error, "Couldn't save the occasion."), { isError: true });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={!!event} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Occasion</DialogTitle>
          <DialogDescription>{event?.title}</DialogDescription>
        </DialogHeader>
        <form onSubmit={save} className="space-y-4">
          <div className="space-y-2">
            <Label htmlFor="edit-occasion">Occasion</Label>
            <NativeSelect id="edit-occasion" value={occasion} onChange={(e) => setOccasion(e.target.value)}>
              <option value="">Not set</option>
              {OCCASIONS.map((value) => <option key={value} value={value}>{capitalize(value)}</option>)}
            </NativeSelect>
          </div>
          <div className="space-y-2">
            <Label htmlFor="edit-dress-code">Dress code</Label>
            <NativeSelect id="edit-dress-code" value={dressCode} onChange={(e) => setDressCode(e.target.value)}>
              <option value="">Not set</option>
              {DRESS_CODES.map((value) => <option key={value} value={value}>{capitalize(value)}</option>)}
            </NativeSelect>
          </div>
          <DialogFooter>
            <Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button>
            <Button type="submit" disabled={saving}>{saving ? "Saving..." : "Save"}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

// Lets the user choose their own pieces for an event (PUT /daily/events/{id}/outfit)
function PickOutfitDialog({ event, onOpenChange, onSaved }: {
  event: CalendarEvent | null;
  onOpenChange: (open: boolean) => void;
  onSaved: (updated: CalendarEvent) => void;
}) {
  return (
    <Dialog open={event !== null} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-2xl max-h-[90dvh] overflow-y-auto">
        {event && <PickOutfitBody key={event.id} event={event} onClose={() => onOpenChange(false)} onSaved={onSaved} />}
      </DialogContent>
    </Dialog>
  );
}

function PickOutfitBody({ event, onClose, onSaved }: { event: CalendarEvent; onClose: () => void; onSaved: (updated: CalendarEvent) => void }) {
  const { apiJson } = useApi();
  const { showToast } = useToast();
  const [selected, setSelected] = useState<number[]>(() => event.planned_items.map((item) => item.id));
  const [saving, setSaving] = useState(false);

  const save = async () => {
    setSaving(true);
    try {
      const updated = await apiJson<CalendarEvent>(`/daily/events/${event.id}/outfit`, "PUT", { item_ids: selected });
      onSaved(updated);
      showToast("Your outfit is set for this event.");
      onClose();
    } catch (error) {
      showToast(errorMessage(error, "Couldn't save this outfit."), { isError: true });
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <DialogHeader>
        <DialogTitle>Pick your outfit</DialogTitle>
        <DialogDescription>Choose up to 12 pieces to wear to {event.title}.</DialogDescription>
      </DialogHeader>
      <ItemPicker selected={selected} onChange={setSelected} max={12} />
      <DialogFooter>
        <Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button onClick={save} disabled={saving || selected.length === 0}>
          {saving ? <Loader2 className="animate-spin" /> : <Check />} Use this outfit
        </Button>
      </DialogFooter>
    </>
  );
}

function EventCard({ event, busy, onPlan, onSwap, onAccept, onEdit, onDelete, onPick }: {
  event: CalendarEvent;
  busy: boolean;
  onPlan: () => void;
  onSwap: () => void;
  onAccept: () => void;
  onEdit: () => void;
  onDelete: () => void;
  onPick: () => void;
}) {
  const [menuOpen, setMenuOpen] = useState(false);
  const hasPlan = event.planned_items.length > 0;

  return (
    <li className="rounded-2xl border bg-card p-4">
      <div className="flex items-start gap-3">
        <div className="min-w-0 grow">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <span className="text-xs font-medium text-brand tabular-nums">{eventTime(event.starts_at, event.ends_at, event.all_day)}</span>
            {event.source !== "manual" && (
              <span className="text-[11px] text-muted-foreground">· {PROVIDER_NAMES[event.source]}</span>
            )}
          </div>
          <p className="font-semibold mt-0.5 break-words">{event.title}</p>
          {event.location && (
            <p className="text-xs text-muted-foreground mt-0.5 flex items-center gap-1 truncate">
              <MapPin className="size-3 shrink-0" /> {event.location}
            </p>
          )}
          <div className="flex flex-wrap gap-1.5 mt-2">
            <button type="button" onClick={onEdit} className="rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring" aria-label="Edit occasion and dress code">
              {event.occasion ? (
                <Badge variant="secondary">{capitalize(event.occasion)} <Pencil /></Badge>
              ) : (
                <Badge variant="outline">Set occasion <Pencil /></Badge>
              )}
            </button>
            {event.dress_code && <Badge variant="outline">{capitalize(event.dress_code)}</Badge>}
            {event.plan_status === "accepted" && <Badge variant="success"><CalendarCheck /> Outfit set</Badge>}
            {event.plan_status === "suggested" && <Badge variant="default"><Sparkles /> Suggested</Badge>}
          </div>
        </div>
        <div className="relative shrink-0">
          <Button size="icon-sm" variant="ghost" aria-label="More actions" aria-expanded={menuOpen} onClick={() => setMenuOpen((value) => !value)}>
            <MoreHorizontal />
          </Button>
          {menuOpen && (
            <>
              <button type="button" aria-hidden="true" tabIndex={-1} className="fixed inset-0 z-10 cursor-default" onClick={() => setMenuOpen(false)} />
              <div role="menu" className="absolute right-0 top-9 z-20 w-44 rounded-xl border bg-card p-1 shadow-2xl">
                <button role="menuitem" type="button" className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-sm hover:bg-accent" onClick={() => { setMenuOpen(false); onEdit(); }}>
                  <Pencil className="size-4" /> Edit occasion
                </button>
                {event.source === "manual" && (
                  <button role="menuitem" type="button" className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-sm text-danger hover:bg-accent" onClick={() => { setMenuOpen(false); onDelete(); }}>
                    <Trash2 className="size-4" /> Delete event
                  </button>
                )}
              </div>
            </>
          )}
        </div>
      </div>

      <div className="mt-3 rounded-xl bg-background/50 border p-3">
        {hasPlan ? (
          <div className="flex flex-col sm:flex-row sm:items-center gap-3">
            <OutfitStrip items={event.planned_items} size="md" className="grow" />
            <div className="flex flex-wrap gap-2 sm:justify-end">
              {event.plan_status !== "accepted" && (
                <Button size="sm" onClick={onAccept} disabled={busy}><Check /> Accept</Button>
              )}
              <Button size="sm" variant="secondary" onClick={onSwap} disabled={busy}><Repeat /> Swap</Button>
              <Button size="sm" variant="ghost" onClick={onPick} disabled={busy}><Shirt /> Pick my own</Button>
              <Button size="sm" variant="ghost" onClick={onPlan} disabled={busy} aria-label="Re-plan this outfit">
                {busy ? <Loader2 className="animate-spin" /> : <RefreshCw />} Re-plan
              </Button>
            </div>
          </div>
        ) : (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-sm text-muted-foreground">No outfit planned yet.</p>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="ghost" onClick={onPick} disabled={busy}><Shirt /> Pick my own</Button>
              <Button size="sm" variant="secondary" onClick={onPlan} disabled={busy}>
                {busy ? <Loader2 className="animate-spin" /> : <Wand2 />} Plan outfit
              </Button>
            </div>
          </div>
        )}
      </div>
    </li>
  );
}

export default function Events() {
  const connections = useResource<ConnectionsResponse>("/daily/calendar/connections");
  const events = useResource<EventsResponse>(EVENTS_PATH);
  const { apiJson, isReady } = useApi();
  const apiDelete = useApiDelete();
  const { showToast } = useToast();
  const navigate = useNavigate();
  const [params] = useSearchParams();

  const [busyProvider, setBusyProvider] = useState<CalendarProvider | null>(null);
  const [busyEvents, setBusyEvents] = useState<Record<number, boolean>>({});
  const [syncing, setSyncing] = useState(false);
  const [planningAll, setPlanningAll] = useState(false);
  const [addOpen, setAddOpen] = useState(false);
  const [editing, setEditing] = useState<CalendarEvent | null>(null);
  const [picking, setPicking] = useState<CalendarEvent | null>(null);
  const [disconnecting, setDisconnecting] = useState<CalendarProvider | null>(null);
  const [deleting, setDeleting] = useState<CalendarEvent | null>(null);
  const handledCallback = useRef(false);

  const returningFromProvider = !!params.get("code") || !!params.get("error");
  const { reload: reloadConnections } = connections;
  const { reload: reloadEvents } = events;

  // Back from the calendar provider: finish the connection, then tidy the address bar
  useEffect(() => {
    if (!isReady || handledCallback.current) return;
    const code = params.get("code");
    const state = params.get("state");
    const source = params.get("source") as CalendarProvider | null;
    const providerError = params.get("error");
    if (providerError) {
      handledCallback.current = true;
      showToast("The calendar wasn't connected.", { isError: true });
      navigate("/events", { replace: true });
      return;
    }
    if (!code || !state || !source) return;
    handledCallback.current = true;
    apiJson<{ connection: CalendarConnection; synced: number }>(`/daily/calendar/${source}/callback`, "POST", {
      code,
      state,
      redirect_uri: `${window.location.origin}/events`,
    })
      .then(({ synced }) => {
        showToast(`${PROVIDER_NAMES[source] ?? "Calendar"} connected. ${synced} events synced.`);
        reloadConnections();
        reloadEvents();
      })
      .catch((error) => showToast(errorMessage(error, "Couldn't finish connecting your calendar."), { isError: true }))
      .finally(() => navigate("/events", { replace: true }));
  }, [isReady, params, apiJson, navigate, showToast, reloadConnections, reloadEvents]);

  const setEventBusy = (id: number, value: boolean) => setBusyEvents((current) => ({ ...current, [id]: value }));
  const replaceEvent = (updated: CalendarEvent) =>
    events.setData((current) => ({ events: current.events.map((item) => (item.id === updated.id ? updated : item)) }));

  const connect = async (provider: CalendarProvider) => {
    setBusyProvider(provider);
    try {
      const { authorize_url } = await apiJson<{ authorize_url: string }>(`/daily/calendar/${provider}/connect`, "POST", {
        redirect_uri: `${window.location.origin}/events`,
      });
      window.location.assign(authorize_url);
    } catch (error) {
      showToast(errorMessage(error, "Couldn't start connecting your calendar."), { isError: true });
      setBusyProvider(null);
    }
  };

  const disconnect = async (provider: CalendarProvider) => {
    try {
      await apiDelete(`/daily/calendar/${provider}`);
      showToast(`${PROVIDER_NAMES[provider]} disconnected.`);
      connections.reload();
      events.reload();
    } catch (error) {
      showToast(errorMessage(error, "Couldn't disconnect."), { isError: true });
    }
  };

  const sync = async () => {
    setSyncing(true);
    try {
      const { synced } = await apiJson<{ synced: number }>("/daily/calendar/sync", "POST");
      showToast(synced === 1 ? "1 event synced." : `${synced} events synced.`);
      connections.reload();
      events.reload();
    } catch (error) {
      showToast(errorMessage(error, "Couldn't sync your calendars."), { isError: true });
    } finally {
      setSyncing(false);
    }
  };

  const planAll = async () => {
    setPlanningAll(true);
    try {
      const result = await apiJson<{ planned: number; events: CalendarEvent[] }>("/daily/events/plan", "POST", { days: DAYS });
      const byId = new Map(result.events.map((item) => [item.id, item]));
      events.setData((current) => ({ events: current.events.map((item) => byId.get(item.id) ?? item) }));
      showToast(result.planned === 0 ? "Everything already has an outfit." : `Planned ${result.planned} ${result.planned === 1 ? "outfit" : "outfits"}.`);
    } catch (error) {
      showToast(errorMessage(error, "Couldn't plan outfits."), { isError: true });
    } finally {
      setPlanningAll(false);
    }
  };

  const eventAction = async (event: CalendarEvent, action: "plan" | "swap" | "accept") => {
    setEventBusy(event.id, true);
    try {
      const updated = await apiJson<CalendarEvent>(`/daily/events/${event.id}/${action}`, "POST");
      replaceEvent(updated);
      if (action === "accept") showToast("Outfit set for this event.");
    } catch (error) {
      if (action === "swap" && error instanceof ApiError && error.status === 409) {
        showToast("No other outfit fits this event right now. Try adding more clothes.", { isError: true });
      } else {
        showToast(errorMessage(error, "Couldn't update this outfit."), { isError: true });
      }
    } finally {
      setEventBusy(event.id, false);
    }
  };

  const removeEvent = async (event: CalendarEvent) => {
    try {
      await apiDelete(`/daily/events/${event.id}`);
      events.setData((current) => ({ events: current.events.filter((item) => item.id !== event.id) }));
      showToast("Event deleted.");
    } catch (error) {
      showToast(errorMessage(error, "Couldn't delete that event."), { isError: true });
    }
  };

  const connectionData = connections.data;
  const demo = connectionData?.mode === "demo";
  const providers: CalendarProvider[] = connectionData?.providers ?? ["google", "outlook"];
  const connected = connectionData?.connections ?? [];
  const upcoming = events.data ? sortEvents(events.data.events) : [];
  const unplanned = upcoming.filter((event) => event.plan_status === "none").length;

  const groups: { key: string; items: CalendarEvent[] }[] = [];
  for (const event of upcoming) {
    const key = eventDateKey(event.starts_at, event.all_day);
    const last = groups[groups.length - 1];
    if (last && last.key === key) last.items.push(event);
    else groups.push({ key, items: [event] });
  }

  return (
    <div className="max-w-4xl pb-8">
      <PageHeader title="Events" description="Upcoming plans, each with an outfit ready.">
        <div className="flex flex-wrap items-center gap-2">
          <FeatureDemoBadge feature="calendar_sync" />
          <Button size="sm" variant="secondary" onClick={() => setAddOpen(true)}><Plus /> Add event</Button>
          <Button size="sm" onClick={planAll} disabled={planningAll || upcoming.length === 0}>
            {planningAll ? <Loader2 className="animate-spin" /> : <Wand2 />} Plan outfits
          </Button>
        </div>
      </PageHeader>

      {returningFromProvider && (
        <div className="mb-4 flex items-center gap-2 rounded-xl border border-indigo-500/40 bg-indigo-500/10 px-4 py-3 text-sm" role="status">
          <Loader2 className="size-4 animate-spin" /> Connecting your calendar...
        </div>
      )}

      <section aria-labelledby="calendars-heading" className="mb-8">
        <div className="flex items-center justify-between mb-3">
          <h3 id="calendars-heading" className="text-sm font-semibold">Calendars</h3>
          {connected.length > 0 && (
            <Button size="sm" variant="ghost" onClick={sync} disabled={syncing}>
              <RefreshCw className={syncing ? "animate-spin" : undefined} /> {syncing ? "Syncing..." : "Sync now"}
            </Button>
          )}
        </div>
        {connections.error ? (
          <LoadError icon={CalendarClock} title="Couldn't load your calendars" error={connections.error} onRetry={connections.retry} />
        ) : connections.loading ? (
          <div className="grid sm:grid-cols-2 gap-3">
            <div className="skeleton h-32 rounded-2xl" />
            <div className="skeleton h-32 rounded-2xl" />
          </div>
        ) : (
          <div className="grid sm:grid-cols-2 gap-3">
            {providers.map((provider) => (
              <ConnectionCard
                key={provider}
                provider={provider}
                connection={connected.find((item) => item.provider === provider)}
                demo={demo}
                busy={busyProvider === provider}
                onConnect={() => connect(provider)}
                onDisconnect={() => setDisconnecting(provider)}
              />
            ))}
          </div>
        )}
      </section>

      <section aria-labelledby="upcoming-heading">
        <div className="flex flex-wrap items-baseline justify-between gap-2 mb-3">
          <h3 id="upcoming-heading" className="text-sm font-semibold">Next {DAYS} days</h3>
          {unplanned > 0 && <span className="text-xs text-muted-foreground">{unplanned} without an outfit</span>}
        </div>
        {events.error ? (
          <LoadError icon={CalendarClock} title="Couldn't load your events" error={events.error} onRetry={events.retry} />
        ) : events.loading ? (
          <CardSkeleton rows={3} className="h-40" />
        ) : upcoming.length === 0 ? (
          <EmptyState icon={CalendarPlus} title="No upcoming events" description="Connect a calendar or add an event, and we'll plan what to wear.">
            <div className="flex flex-wrap justify-center gap-2">
              <Button onClick={() => setAddOpen(true)}><Plus /> Add event</Button>
              <Button variant="ghost" asChild><Link to="/today">Back to today</Link></Button>
            </div>
          </EmptyState>
        ) : (
          <div className="space-y-6">
            {groups.map((group) => (
              <div key={group.key}>
                <h4 className="sticky top-0 z-[1] -mx-1 mb-2 bg-background/90 px-1 py-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground backdrop-blur">
                  {dayLabel(group.key)}
                </h4>
                <ul className="space-y-3">
                  {group.items.map((event) => (
                    <EventCard
                      key={event.id}
                      event={event}
                      busy={!!busyEvents[event.id] || planningAll}
                      onPlan={() => eventAction(event, "plan")}
                      onSwap={() => eventAction(event, "swap")}
                      onAccept={() => eventAction(event, "accept")}
                      onEdit={() => setEditing(event)}
                      onDelete={() => setDeleting(event)}
                      onPick={() => setPicking(event)}
                    />
                  ))}
                </ul>
              </div>
            ))}
          </div>
        )}
      </section>

      <AddEventDialog
        open={addOpen}
        onOpenChange={setAddOpen}
        onCreated={(created) => events.setData((current) => ({ events: sortEvents([...current.events, created]) }))}
      />
      <EditOccasionDialog
        event={editing}
        onOpenChange={(open) => !open && setEditing(null)}
        onSaved={(updated) => {
          replaceEvent(updated);
          showToast("Occasion saved.", { action: { label: "Re-plan", onClick: () => eventAction(updated, "plan") } });
        }}
      />
      <PickOutfitDialog
        event={picking}
        onOpenChange={(open) => !open && setPicking(null)}
        onSaved={replaceEvent}
      />
      <ConfirmDialog
        open={!!disconnecting}
        onOpenChange={(open) => !open && setDisconnecting(null)}
        title={`Disconnect ${disconnecting ? PROVIDER_NAMES[disconnecting] : "calendar"}?`}
        description="Its synced events and their planned outfits will be removed from Style Matrix."
        confirmLabel="Disconnect"
        onConfirm={() => (disconnecting ? disconnect(disconnecting) : undefined)}
      />
      <ConfirmDialog
        open={!!deleting}
        onOpenChange={(open) => !open && setDeleting(null)}
        title="Delete this event?"
        description={deleting?.title}
        confirmLabel="Delete"
        onConfirm={() => (deleting ? removeEvent(deleting) : undefined)}
      />
    </div>
  );
}
