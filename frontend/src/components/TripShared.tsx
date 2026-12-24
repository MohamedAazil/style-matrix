import { CardSkeleton } from "@/components/daily/LoadError";
import { DayPlanList, PackProgress, ReadOnlyPacking, TripStatTiles } from "@/components/daily/TripPieces";
import { ForecastStrip } from "@/components/daily/WeatherBits";
import PublicLayout from "@/components/PublicLayout";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/page-states";
import { ApiError } from "@/lib/apiError";
import { capitalize, dateRange, plural } from "@/lib/daily/format";
import type { PublicTrip } from "@/lib/daily/types";
import { publicJson } from "@/lib/publicApi";
import { Luggage, RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

interface LoadState {
  token: string | undefined;
  trip: PublicTrip | null;
  status: "ready" | "not_found" | "error";
}

// Public page: no login, and it shows only what the share link was made for
export default function TripShared() {
  const { token } = useParams();
  const [state, setState] = useState<LoadState | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!token) return;
    let isCurrent = true;
    publicJson<PublicTrip>(`/daily/trips/${encodeURIComponent(token)}`)
      .then((trip) => {
        if (isCurrent) setState({ token, trip, status: "ready" });
      })
      .catch((error) => {
        if (!isCurrent) return;
        const notFound = error instanceof ApiError && error.status === 404;
        setState({ token, trip: null, status: notFound ? "not_found" : "error" });
      });
    return () => {
      isCurrent = false;
    };
  }, [token, attempt]);

  useEffect(() => {
    if (state?.trip) document.title = `Packing list: ${state.trip.destination} · Style Matrix`;
  }, [state?.trip]);

  const current = state && state.token === token ? state : null;
  const missing = !token || current?.status === "not_found";

  return (
    <PublicLayout>
      {missing ? (
        <EmptyState icon={Luggage} title="This packing list isn't available" description="The link may have been turned off by its owner, or it was typed incorrectly.">
          <Button asChild><Link to="/login">Plan your own trip</Link></Button>
        </EmptyState>
      ) : current?.status === "error" ? (
        <EmptyState icon={Luggage} title="Couldn't load this packing list" description="Please check your connection and try again.">
          <Button
            variant="secondary"
            onClick={() => {
              setState(null);
              setAttempt((value) => value + 1);
            }}
          >
            <RefreshCw /> Try again
          </Button>
        </EmptyState>
      ) : !current?.trip ? (
        <div>
          <div className="h-28 rounded-3xl skeleton mb-6" />
          <CardSkeleton rows={3} className="h-24" />
        </div>
      ) : (
        <article className="space-y-8 pb-8">
          <header className="rounded-3xl border hero-surface p-5 md:p-6">
            <p className="text-xs font-medium uppercase tracking-wide text-brand">Shared packing list</p>
            <h1 className="mt-1 text-2xl md:text-3xl font-bold tracking-tight">{current.trip.destination}</h1>
            <p className="mt-1 text-sm text-muted-foreground">
              {current.trip.country && `${current.trip.country} · `}
              {dateRange(current.trip.start_date, current.trip.end_date)} · {plural(current.trip.days, "day")}
            </p>
            {current.trip.activities.length > 0 && (
              <div className="mt-3 flex flex-wrap gap-1.5">
                {current.trip.activities.map((activity) => <Badge key={activity} variant="secondary">{capitalize(activity)}</Badge>)}
              </div>
            )}
          </header>

          <TripStatTiles stats={current.trip.stats} />

          {current.trip.forecast.length > 0 && (
            <section aria-labelledby="shared-forecast">
              <h2 id="shared-forecast" className="mb-3 text-sm font-semibold">Forecast</h2>
              <ForecastStrip forecast={current.trip.forecast} />
            </section>
          )}

          <section aria-labelledby="shared-days">
            <h2 id="shared-days" className="mb-3 text-sm font-semibold">Day by day</h2>
            <DayPlanList plans={current.trip.day_plans} />
          </section>

          {current.trip.packing_items.length > 0 && (
            <section aria-labelledby="shared-packing">
              <h2 id="shared-packing" className="mb-3 text-sm font-semibold">Packing list</h2>
              <PackProgress packed={current.trip.stats.packed} total={current.trip.stats.total} className="mb-3" />
              <ReadOnlyPacking items={current.trip.packing_items} />
            </section>
          )}

          <div className="rounded-2xl border border-indigo-500/40 bg-indigo-500/10 p-5 text-center">
            <p className="font-semibold">Pack smarter for your next trip</p>
            <p className="mt-1 text-sm text-muted-foreground">Style Matrix builds a capsule from your own clothes and the forecast.</p>
            <Button asChild className="mt-4"><Link to="/login">Try it free</Link></Button>
          </div>
        </article>
      )}
    </PublicLayout>
  );
}
