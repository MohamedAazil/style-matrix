import { Button } from "@/components/ui/button";
import { DemoBadge } from "@/components/ui/feature-states";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { useToast } from "@/context/ToastContext";
import { useApi } from "@/hooks/useApi";
import { errorMessage } from "@/lib/apiError";
import { allTimezones, browserTimezone, currentCoords } from "@/lib/daily/api";
import {
  currentPushSubscription, notificationPermission, pushSupported, PushUnavailable, subscribeBrowser, unsubscribeBrowser,
} from "@/lib/daily/push";
import type { DailySettings, InboxNotification } from "@/lib/daily/types";
import { useResource } from "@/lib/daily/useResource";
import { cn } from "@/lib/utils";
import { BellRing, Loader2, LocateFixed, MapPin, Send, Smartphone } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { useLocation, useNavigate } from "react-router-dom";

interface Form {
  enabled: boolean;
  time: string;
  timezone: string;
  location: string;
  latitude: number | null;
  longitude: number | null;
}

const formFrom = (settings: DailySettings): Form => ({
  enabled: settings.notify_enabled,
  time: settings.notify_time,
  // A fresh account still has the server default; suggest the browser's zone instead
  timezone: settings.timezone === "UTC" && !settings.notify_enabled ? browserTimezone() : settings.timezone,
  location: settings.location_name ?? "",
  latitude: settings.latitude,
  longitude: settings.longitude,
});

function Switch({ id, checked, onChange, label }: { id: string; checked: boolean; onChange: (value: boolean) => void; label: string }) {
  return (
    <button
      id={id}
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      onClick={() => onChange(!checked)}
      className={cn(
        "relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
        checked ? "bg-indigo-500" : "bg-muted",
      )}
    >
      <span className={cn("inline-block size-5 rounded-full bg-white shadow transition-transform", checked ? "translate-x-5" : "translate-x-0.5")} />
    </button>
  );
}

// "Morning outfit" section of Settings (anchor #notifications)
export function MorningNotifications() {
  const settings = useResource<DailySettings>("/daily/settings");
  const { apiJson } = useApi();
  const { showToast } = useToast();
  const navigate = useNavigate();
  const location = useLocation();
  const sectionRef = useRef<HTMLElement | null>(null);

  const [form, setForm] = useState<Form | null>(null);
  const [loadedFrom, setLoadedFrom] = useState<DailySettings | null>(null);
  const [saving, setSaving] = useState(false);
  const [locating, setLocating] = useState(false);
  const [testing, setTesting] = useState(false);
  const [pushBusy, setPushBusy] = useState(false);
  const [deviceSubscribed, setDeviceSubscribed] = useState<boolean | null>(null);
  const timezones = useMemo(allTimezones, []);

  // Take the server's values whenever they (re)load
  if (settings.data && settings.data !== loadedFrom) {
    setLoadedFrom(settings.data);
    setForm(formFrom(settings.data));
  }

  useEffect(() => {
    let isCurrent = true;
    currentPushSubscription().then((subscription) => {
      if (isCurrent) setDeviceSubscribed(!!subscription);
    });
    return () => {
      isCurrent = false;
    };
  }, []);

  // Deep links such as /settings#notifications land on this section
  useEffect(() => {
    if (location.hash === "#notifications" && form) {
      sectionRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }, [location.hash, form]);

  const update = (patch: Partial<Form>) => setForm((current) => (current ? { ...current, ...patch } : current));

  const save = async (event: FormEvent) => {
    event.preventDefault();
    if (!form || !settings.data) return;
    const next = form;
    const original = settings.data;
    const locationChanged = next.location.trim() !== (original.location_name ?? "") || next.latitude !== original.latitude;
    const body: Record<string, unknown> = {
      notify_enabled: next.enabled,
      notify_time: next.time,
      timezone: next.timezone,
    };
    if (locationChanged) {
      if (!next.location.trim()) {
        body.location_name = null;
      } else if (next.latitude !== null && next.longitude !== null && next.latitude !== original.latitude) {
        Object.assign(body, { location_name: next.location.trim(), latitude: next.latitude, longitude: next.longitude });
      } else {
        // A typed city: the server looks it up
        body.location_name = next.location.trim();
      }
    }
    setSaving(true);
    try {
      const saved = await apiJson<DailySettings>("/daily/settings", "PUT", body);
      settings.setData(() => saved);
      showToast(saved.notify_enabled ? `Morning outfits on, at ${saved.notify_time}.` : "Notification settings saved.");
    } catch (error) {
      showToast(errorMessage(error, "Couldn't save notification settings."), { isError: true });
    } finally {
      setSaving(false);
    }
  };

  const locate = async () => {
    setLocating(true);
    try {
      const coords = await currentCoords();
      update({ location: "Current location", ...coords });
    } catch {
      showToast("Couldn't get your location. Type your city instead.", { isError: true });
    } finally {
      setLocating(false);
    }
  };

  const enablePush = async () => {
    const key = settings.data?.vapid_public_key;
    if (!key) {
      showToast("Push is in demo mode here. Morning outfits will arrive in your inbox.");
      return;
    }
    setPushBusy(true);
    try {
      const body = await subscribeBrowser(key);
      await apiJson("/daily/push/subscribe", "POST", body);
      setDeviceSubscribed(true);
      settings.reload();
      showToast("Push is on for this device.");
    } catch (error) {
      const message = error instanceof PushUnavailable ? error.message : errorMessage(error, "Couldn't turn on push for this device.");
      showToast(message, { isError: true });
    } finally {
      setPushBusy(false);
    }
  };

  const disablePush = async () => {
    setPushBusy(true);
    try {
      const endpoint = await unsubscribeBrowser();
      if (endpoint) await apiJson("/daily/push/unsubscribe", "POST", { endpoint });
      setDeviceSubscribed(false);
      settings.reload();
      showToast("Push is off for this device.");
    } catch (error) {
      showToast(errorMessage(error, "Couldn't turn off push."), { isError: true });
    } finally {
      setPushBusy(false);
    }
  };

  const sendTest = async () => {
    setTesting(true);
    try {
      await apiJson<InboxNotification>("/daily/push/test", "POST");
      showToast("Test sent. It's in your inbox too.", { action: { label: "Open inbox", onClick: () => navigate("/notifications") } });
    } catch (error) {
      showToast(errorMessage(error, "Couldn't send a test."), { isError: true });
    } finally {
      setTesting(false);
    }
  };

  const data = settings.data;
  const demo = data?.push_mode === "demo" || !data?.vapid_public_key;
  const supported = pushSupported();
  const permission = notificationPermission();
  const nextAt = data?.next_notification_at
    ? new Date(data.next_notification_at).toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" })
    : null;
  const timezoneOptions = form && !timezones.includes(form.timezone) ? [form.timezone, ...timezones] : timezones;

  return (
    <section id="notifications" ref={sectionRef} aria-labelledby="notifications-heading" className="scroll-mt-6 rounded-2xl border bg-card p-4 space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 id="notifications-heading" className="text-sm font-semibold flex items-center gap-2">
            <BellRing className="size-4 text-brand" /> Morning outfit
          </h3>
          <p className="text-xs text-muted-foreground mt-1">An outfit picked for the weather and your plans, sent every morning.</p>
        </div>
        {data && demo && <DemoBadge title="Push runs in demo mode. Morning outfits arrive in your in-app inbox." />}
      </div>

      {settings.error ? (
        <div className="flex items-center justify-between gap-3 rounded-xl border border-dashed p-3 text-sm">
          <span className="text-muted-foreground">{errorMessage(settings.error, "Couldn't load notification settings.")}</span>
          <Button size="sm" variant="secondary" onClick={settings.retry}>Try again</Button>
        </div>
      ) : !form || !data ? (
        <div aria-busy="true" aria-label="Loading" className="space-y-3">
          <div className="h-9 rounded-md skeleton" />
          <div className="h-9 rounded-md skeleton" />
        </div>
      ) : (
        <form onSubmit={save} className="space-y-4">
          <div className="flex items-center justify-between gap-4 rounded-xl bg-background/50 border p-3">
            <Label htmlFor="notify-enabled" className="flex-col items-start gap-1">
              <span>Send my outfit every morning</span>
              <span className="text-xs font-normal text-muted-foreground">
                {data.notify_enabled && nextAt ? `Next one: ${nextAt}` : "Off"}
              </span>
            </Label>
            <Switch id="notify-enabled" checked={form.enabled} onChange={(enabled) => update({ enabled })} label="Send my outfit every morning" />
          </div>

          <div className="grid sm:grid-cols-2 gap-4">
            <div className="space-y-2">
              <Label htmlFor="notify-time">Time</Label>
              <Input id="notify-time" type="time" value={form.time} onChange={(e) => update({ time: e.target.value })} required />
            </div>
            <div className="space-y-2">
              <Label htmlFor="notify-timezone">Time zone</Label>
              <NativeSelect id="notify-timezone" value={form.timezone} onChange={(e) => update({ timezone: e.target.value })}>
                {timezoneOptions.map((zone) => <option key={zone} value={zone}>{zone.replace(/_/g, " ")}</option>)}
              </NativeSelect>
            </div>
          </div>

          <div className="space-y-2">
            <Label htmlFor="notify-location">City for the weather</Label>
            <div className="flex gap-2">
              <div className="relative grow">
                <MapPin className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
                <Input
                  id="notify-location"
                  value={form.location}
                  onChange={(e) => update({ location: e.target.value, latitude: null, longitude: null })}
                  placeholder="e.g. London"
                  maxLength={120}
                  className="pl-9"
                />
              </div>
              <Button type="button" variant="secondary" onClick={locate} disabled={locating} aria-label="Use my location">
                {locating ? <Loader2 className="animate-spin" /> : <LocateFixed />}
                <span className="hidden sm:inline">Use my location</span>
              </Button>
            </div>
            <p className="text-xs text-muted-foreground">Rounded to about 1 km. Leave empty to skip the weather.</p>
          </div>

          <div className="rounded-xl bg-background/50 border p-3 space-y-3">
            <div className="flex items-start gap-3">
              <Smartphone className="size-4 mt-0.5 text-brand shrink-0" />
              <div className="min-w-0 grow text-sm">
                <p className="font-medium">Push on this device</p>
                <p className="text-xs text-muted-foreground mt-0.5">
                  {demo
                    ? "Demo mode: notifications land in your in-app inbox instead of your lock screen."
                    : !supported
                      ? "This browser can't receive push. Install the app or use your inbox."
                      : permission === "denied"
                        ? "Notifications are blocked for this site in your browser settings."
                        : deviceSubscribed
                          ? `On. ${data.push_subscriptions === 1 ? "1 device" : `${data.push_subscriptions} devices`} subscribed.`
                          : "Off on this device."}
                </p>
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              {deviceSubscribed ? (
                <Button type="button" size="sm" variant="ghost" onClick={disablePush} disabled={pushBusy}>Turn off push</Button>
              ) : (
                <Button type="button" size="sm" variant="secondary" onClick={enablePush} disabled={pushBusy || (!demo && (!supported || permission === "denied"))}>
                  {pushBusy ? <Loader2 className="animate-spin" /> : <BellRing />} Enable push
                </Button>
              )}
              <Button type="button" size="sm" variant="outline" onClick={sendTest} disabled={testing}>
                {testing ? <Loader2 className="animate-spin" /> : <Send />} Send a test
              </Button>
            </div>
          </div>

          <Button type="submit" disabled={saving}>{saving ? "Saving..." : "Save notification settings"}</Button>
        </form>
      )}
    </section>
  );
}
