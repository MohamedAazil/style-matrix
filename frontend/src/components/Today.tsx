import { CardSkeleton, LoadError } from "@/components/daily/LoadError";
import { OutfitHero, OutfitStrip } from "@/components/daily/OutfitStrip";
import { WeatherChip } from "@/components/daily/WeatherBits";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { FeatureDemoBadge } from "@/components/ui/feature-states";
import { EmptyState } from "@/components/ui/page-states";
import { useToast } from "@/context/ToastContext";
import { useApi } from "@/hooks/useApi";
import { errorMessage } from "@/lib/apiError";
import { currentCoords } from "@/lib/daily/api";
import { parseDate, plural } from "@/lib/daily/format";
import type { DailySettings, TodayResponse } from "@/lib/daily/types";
import { useResource } from "@/lib/daily/useResource";
import { isFeatureEnabled, useFeatures } from "@/lib/features";
import { ImpactTeaser, Onboarding, QuickActions, UpcomingEvents } from "@/components/daily/TodayExtras";
import {
  ArrowRight, BellRing, Check, LocateFixed, Shirt, Shuffle, Sparkles, Sun, WashingMachine,
} from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

const COORDS_KEY = "sm-today-coords";

function savedCoords(): { latitude: number; longitude: number } | null {
  try {
    const raw = sessionStorage.getItem(COORDS_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export default function Today() {
  const [coords, setCoords] = useState(savedCoords);
  const [index, setIndex] = useState(0);
  const [wearing, setWearing] = useState(false);
  const [wornKey, setWornKey] = useState<string | null>(null);
  const [locating, setLocating] = useState(false);

  const path = coords ? `/daily/today?lat=${coords.latitude}&lon=${coords.longitude}` : "/daily/today";
  const today = useResource<TodayResponse>(path);
  const settings = useResource<DailySettings>("/daily/settings");
  const { apiJson } = useApi();
  const { showToast } = useToast();
  const { data: features } = useFeatures();

  const data = today.data;
  const outfits = data?.outfits ?? [];
  const current = outfits.length > 0 ? outfits[index % outfits.length] : null;

  const locateMe = async () => {
    setLocating(true);
    try {
      const next = await currentCoords();
      sessionStorage.setItem(COORDS_KEY, JSON.stringify(next));
      setCoords(next);
    } catch {
      showToast("Couldn't get your location. You can set a city in Settings instead.", { isError: true });
    } finally {
      setLocating(false);
    }
  };

  const shuffle = () => {
    setIndex((value) => (value + 1) % Math.max(outfits.length, 1));
    setWornKey(null);
  };

  const wear = async () => {
    if (!current) return;
    setWearing(true);
    try {
      const { outfit_key } = await apiJson<{ outfit_key: string }>("/daily/today/wear", "POST", {
        item_ids: current.items.map((item) => item.id),
      });
      setWornKey(outfit_key);
      showToast("Logged for today. Those pieces are now in the wash.", {
        action: {
          label: "Undo",
          onClick: async () => {
            try {
              await apiJson("/wardrobe/undo-wear", "POST", { outfit_key });
              setWornKey(null);
              today.reload();
              showToast("Undone.");
            } catch (error) {
              showToast(errorMessage(error, "Couldn't undo that. Please try again."), { isError: true });
            }
          },
        },
      });
    } catch (error) {
      showToast(errorMessage(error, "Couldn't log this outfit. Please try again."), { isError: true });
    } finally {
      setWearing(false);
    }
  };

  if (today.error) {
    return <LoadError icon={Sun} title="Couldn't load today" error={today.error} onRetry={today.retry} />;
  }

  if (today.loading || !data) {
    return (
      <div className="space-y-4" aria-busy="true" aria-label="Loading">
        <div className="skeleton h-28 rounded-3xl" />
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          {[0, 1, 2, 3].map((key) => <div key={key} className="skeleton h-16 rounded-2xl" />)}
        </div>
        <div className="grid lg:grid-cols-[1.4fr_1fr] gap-4">
          <div className="skeleton h-96 rounded-2xl" />
          <CardSkeleton rows={3} />
        </div>
      </div>
    );
  }

  const dateText = parseDate(data.date).toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
  const notificationsOff = settings.data && !settings.data.notify_enabled;

  return (
    <div className="pb-8">
      {/* Greeting */}
      <section className="relative overflow-hidden rounded-3xl border hero-surface p-5 md:p-7 mb-6">
        <div className="pointer-events-none absolute -right-16 -top-16 size-56 rounded-full bg-indigo-500/20 blur-3xl" />
        <div className="relative flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <p className="text-sm text-muted-foreground">{dateText}</p>
            <h2 className="text-2xl md:text-3xl font-bold tracking-tight mt-1">{data.greeting}</h2>
            <p className="mt-2 max-w-xl text-sm md:text-base text-foreground/80">{data.headline}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <FeatureDemoBadge feature="daily_push" />
            {data.weather ? (
              <WeatherChip weather={data.weather} />
            ) : (
              <Button size="sm" variant="outline" onClick={locateMe} disabled={locating}>
                <LocateFixed /> {locating ? "Locating..." : "Add weather"}
              </Button>
            )}
          </div>
        </div>
      </section>

      <Onboarding totalItems={data.total_items} morningOn={!!settings.data?.notify_enabled} />
      <QuickActions features={features} />

      <div className="grid lg:grid-cols-[1.4fr_1fr] gap-5">
        {/* Outfit */}
        <section aria-labelledby="today-outfit" className="min-w-0">
          {current ? (
            <div className="rounded-2xl border bg-card overflow-hidden">
              <div className="flex items-center justify-between gap-3 px-4 pt-4 pb-3">
                <div>
                  <h3 id="today-outfit" className="font-semibold flex items-center gap-2">
                    <Sparkles className="size-4 text-brand" /> Today's outfit
                  </h3>
                  <p className="text-xs text-muted-foreground mt-0.5">
                    {outfits.length > 1 ? `Option ${(index % outfits.length) + 1} of ${outfits.length}` : "Best match"}
                    {" · "}{Math.round(current.score * 100)}% match
                  </p>
                </div>
                {wornKey && <Badge variant="success"><Check /> Logged</Badge>}
              </div>
              <div className="px-3">
                <OutfitHero items={current.items} />
              </div>
              <div className="flex flex-wrap items-center gap-2 p-4">
                <Button onClick={wear} disabled={wearing || !!wornKey} className="grow sm:grow-0">
                  <Shirt /> {wornKey ? "Wearing this" : wearing ? "Logging..." : "Wear this"}
                </Button>
                <Button variant="secondary" onClick={shuffle} disabled={outfits.length < 2 || wearing}>
                  <Shuffle /> Shuffle
                </Button>
                <Button variant="ghost" asChild className="ml-auto">
                  <Link to={`/outfits`}>More ideas <ArrowRight /></Link>
                </Button>
              </div>
              {outfits.length > 1 && (
                <div className="border-t px-4 py-3">
                  <p className="text-xs text-muted-foreground mb-2">Other options</p>
                  <div className="flex gap-2 overflow-x-auto pb-1">
                    {outfits.map((outfit, optionIndex) => (
                      <button
                        key={outfit.items.map((item) => item.id).join("-")}
                        type="button"
                        onClick={() => {
                          setIndex(optionIndex);
                          setWornKey(null);
                        }}
                        aria-label={`Show option ${optionIndex + 1}`}
                        aria-pressed={optionIndex === index % outfits.length}
                        className={`shrink-0 rounded-xl border p-1 transition-colors ${
                          optionIndex === index % outfits.length ? "border-indigo-400 bg-indigo-500/10" : "hover:bg-accent"
                        }`}
                      >
                        <OutfitStrip items={outfit.items.slice(0, 3)} size="sm" className="flex-nowrap gap-1" />
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          ) : data.total_items === 0 ? (
            <EmptyState icon={Shirt} title="Add clothes to get a daily outfit" description="Upload a few pieces and an outfit will be waiting for you every morning.">
              <Button asChild><Link to="/upload">Add your first item</Link></Button>
            </EmptyState>
          ) : (
            <EmptyState icon={WashingMachine} title="Nothing clean to suggest" description="Everything that fits today is in the wash. Check your wardrobe to mark pieces clean.">
              <Button variant="secondary" asChild><Link to="/wardrobe">Open wardrobe</Link></Button>
            </EmptyState>
          )}
        </section>

        {/* Side column */}
        <aside className="space-y-4 min-w-0">
          <UpcomingEvents calendarOn={isFeatureEnabled(features, "calendar_sync")} todayEvents={data.events} />

          <section className="rounded-2xl border bg-card p-4" aria-labelledby="today-laundry">
            <h3 id="today-laundry" className="text-sm font-semibold flex items-center gap-2 mb-3">
              <WashingMachine className="size-4 text-brand" /> Laundry
            </h3>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <p className="text-2xl font-bold tabular-nums">{data.laundry.available}</p>
                <p className="text-xs text-muted-foreground">Ready to wear</p>
              </div>
              <div>
                <p className="text-2xl font-bold tabular-nums">{data.laundry.in_wash}</p>
                <p className="text-xs text-muted-foreground">In the wash</p>
              </div>
            </div>
            {data.laundry.available + data.laundry.in_wash > 0 && (
              <div className="mt-3 h-1.5 rounded-full bg-muted overflow-hidden" aria-hidden="true">
                <div
                  className="h-full bg-emerald-500"
                  style={{ width: `${(data.laundry.available / (data.laundry.available + data.laundry.in_wash)) * 100}%` }}
                />
              </div>
            )}
          </section>

          <ImpactTeaser impactOn={isFeatureEnabled(features, "sustainability")} />

          {notificationsOff && (
            <section className="rounded-2xl border border-indigo-500/40 bg-indigo-500/10 p-4">
              <h3 className="text-sm font-semibold flex items-center gap-2"><BellRing className="size-4 text-brand" /> Get this every morning</h3>
              <p className="text-sm text-muted-foreground mt-1">
                We'll send your outfit at a time you choose, before you open the wardrobe.
              </p>
              <Button size="sm" className="mt-3" asChild>
                <Link to="/settings#notifications">Turn on morning outfits</Link>
              </Button>
            </section>
          )}

          {data.weather === null && !coords && (
            <p className="text-xs text-muted-foreground px-1">
              Tip: save your city in <Link to="/settings#notifications" className="text-brand hover:underline">Settings</Link> so
              {" "}suggestions always match the weather.
            </p>
          )}

          {data.total_items > 0 && (
            <p className="text-xs text-muted-foreground px-1">Picked from {plural(data.total_items, "piece")} in your wardrobe.</p>
          )}
        </aside>
      </div>
    </div>
  );
}
