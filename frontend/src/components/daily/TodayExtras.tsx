import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/page-states";
import { useAppContext } from "@/context/AppContext";
import { capitalize, dayLabel, eventDateKey, eventTime } from "@/lib/daily/format";
import type { CalendarEvent, TodayEvent } from "@/lib/daily/types";
import { isFeatureEnabled, type FeatureName, type FeaturesResponse } from "@/lib/features";
import { formatMoney, formatNumber, formatPercent } from "@/lib/moat/format";
import type { ImpactDashboard } from "@/lib/moat/types";
import { useResource } from "@/lib/moat/useResource";
import { cn } from "@/lib/utils";
import { motion } from "framer-motion";
import {
  ArrowRight, BarChart3, BellRing, CalendarCheck, CalendarClock, Camera, Check, Leaf, Luggage, MessageCircle,
  ScanFace, Shirt, UserRound, X, type LucideIcon,
} from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Badge } from "@/components/ui/badge";

// --- Quick actions ----------------------------------------------------------------

interface QuickAction {
  label: string;
  description: string;
  to: string;
  icon: LucideIcon;
  feature?: FeatureName;
  tone: string;
}

const ASK_PROMPT = "What should I wear today, given my plans and the weather?";

const QUICK_ACTIONS: QuickAction[] = [
  { label: "Log selfie", description: "Snap today's look", to: "/log-selfie", icon: ScanFace, feature: "selfie_logging", tone: "bg-indigo-500/12 text-brand" },
  { label: "Ask stylist", description: "Get a styled answer", to: `/chat?prompt=${encodeURIComponent(ASK_PROMPT)}`, icon: MessageCircle, feature: "chat_stylist", tone: "bg-rose-500/12 text-highlight" },
  { label: "Plan a trip", description: "Pack a capsule", to: "/trips", icon: Luggage, feature: "trips", tone: "bg-sky-500/12 text-info" },
  { label: "Try on", description: "See it on you", to: "/try-on", icon: Shirt, feature: "try_on", tone: "bg-emerald-500/12 text-success" },
];

export function QuickActions({ features }: { features: FeaturesResponse | null }) {
  const actions = QUICK_ACTIONS.filter((action) => !action.feature || isFeatureEnabled(features, action.feature));
  if (actions.length === 0) return null;
  return (
    <nav aria-label="Quick actions" className="mb-6 grid grid-cols-2 gap-3 xl:grid-cols-4">
      {actions.map((action, index) => (
        <motion.div key={action.to} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: index * 0.04, duration: 0.2 }}>
          <Link
            to={action.to}
            className="group flex h-full items-center gap-3 rounded-2xl border bg-card p-3 shadow-xs transition-[border-color,box-shadow,transform] hover:-translate-y-0.5 hover:border-primary/40 hover:shadow-md md:p-4"
          >
            <span className={cn("grid size-10 shrink-0 place-items-center rounded-xl", action.tone)}>
              <action.icon className="size-5" />
            </span>
            <span className="min-w-0">
              <span className="block text-sm font-semibold">{action.label}</span>
              <span className="block truncate text-xs text-muted-foreground">{action.description}</span>
            </span>
          </Link>
        </motion.div>
      ))}
    </nav>
  );
}

// --- First-run onboarding -----------------------------------------------------------

const ONBOARDING_KEY = "sm-onboarding-dismissed";

function readDismissed() {
  try {
    return localStorage.getItem(ONBOARDING_KEY) === "1";
  } catch {
    return false;
  }
}

export function Onboarding({ totalItems, morningOn }: { totalItems: number; morningOn: boolean }) {
  const { user } = useAppContext();
  const [dismissed, setDismissed] = useState(readDismissed);
  const metadata = user?.user_metadata ?? {};
  const steps = [
    {
      title: "Add your first clothes",
      description: "Photograph a few favourites, or import past orders.",
      to: "/upload",
      cta: "Add clothes",
      icon: Camera,
      done: totalItems > 0,
    },
    {
      title: "Set your style profile",
      description: "Body type and colouring make suggestions fit you.",
      to: "/settings#profile",
      cta: "Open profile",
      icon: UserRound,
      done: Boolean(metadata.gender || metadata.bodytype || metadata.skintone),
    },
    {
      title: "Get a morning outfit",
      description: "A ready-made look before you open the wardrobe.",
      to: "/settings#notifications",
      cta: "Turn it on",
      icon: BellRing,
      done: morningOn,
    },
  ];
  const doneCount = steps.filter((step) => step.done).length;
  if (dismissed || doneCount === steps.length) return null;

  const dismiss = () => {
    try {
      localStorage.setItem(ONBOARDING_KEY, "1");
    } catch {
      // Hidden for this visit only
    }
    setDismissed(true);
  };

  return (
    <section aria-labelledby="onboarding-title" className="relative mb-6 overflow-hidden rounded-2xl border border-primary/25 bg-card p-4 md:p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-brand">Get started · {doneCount} of {steps.length}</p>
          <h3 id="onboarding-title" className="mt-1 text-lg font-semibold">Set up Style Matrix in three steps</h3>
        </div>
        <Button variant="ghost" size="sm" onClick={dismiss} className="text-muted-foreground">
          <X /> Skip for now
        </Button>
      </div>
      <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-muted" role="progressbar" aria-valuemin={0} aria-valuemax={steps.length} aria-valuenow={doneCount} aria-label="Setup progress">
        <div className="h-full rounded-full bg-primary transition-[width] duration-500" style={{ width: `${(doneCount / steps.length) * 100}%` }} />
      </div>
      <ol className="mt-4 grid gap-3 md:grid-cols-3">
        {steps.map((step, index) => (
          <li key={step.title} className={cn("flex gap-3 rounded-xl border p-3", step.done ? "bg-muted/40" : "bg-background/40")}>
            <span className={cn(
              "grid size-8 shrink-0 place-items-center rounded-full text-sm font-semibold",
              step.done ? "bg-success/15 text-success" : "bg-primary/12 text-brand",
            )}>
              {step.done ? <Check className="size-4" /> : index + 1}
            </span>
            <div className="min-w-0">
              <p className={cn("text-sm font-semibold", step.done && "text-muted-foreground line-through decoration-1")}>{step.title}</p>
              <p className="mt-0.5 text-xs text-muted-foreground">{step.description}</p>
              {!step.done && (
                <Button size="xs" variant="secondary" asChild className="mt-2">
                  <Link to={step.to}><step.icon /> {step.cta}</Link>
                </Button>
              )}
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}

// --- Upcoming events -------------------------------------------------------------------

export function UpcomingEvents({ calendarOn, todayEvents }: { calendarOn: boolean; todayEvents: TodayEvent[] }) {
  const upcoming = useResource<{ events: CalendarEvent[] }>(calendarOn ? "/daily/events?days=7" : null);
  const [now] = useState(() => Date.now());
  const events = calendarOn && upcoming.data
    ? upcoming.data.events.filter((event) => new Date(event.ends_at ?? event.starts_at).getTime() >= now - 3_600_000).slice(0, 4)
    : null;

  return (
    <section className="rounded-2xl border bg-card p-4" aria-labelledby="today-events">
      <div className="mb-3 flex items-center justify-between">
        <h3 id="today-events" className="flex items-center gap-2 text-sm font-semibold">
          <CalendarClock className="size-4 text-brand" /> Coming up
        </h3>
        {calendarOn && <Link to="/events" className="text-xs font-medium text-brand hover:text-brand-soft">All events</Link>}
      </div>

      {calendarOn && !upcoming.data && !upcoming.error ? (
        <div className="space-y-3" aria-busy="true">
          <Skeleton className="h-9" />
          <Skeleton className="h-9" />
        </div>
      ) : events ? (
        events.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            Nothing this week. <Link to="/events" className="text-brand hover:underline">Add an event</Link> to dress for your plans.
          </p>
        ) : (
          <ul className="space-y-2.5">
            {events.map((event) => (
              <li key={event.id}>
                <Link to="/events" className="flex items-start gap-3 rounded-lg p-1 -m-1 hover:bg-accent/60">
                  <span className="mt-0.5 w-16 shrink-0 text-xs text-muted-foreground tabular-nums">
                    <span className="block font-medium text-foreground/80">{dayLabel(eventDateKey(event.starts_at, event.all_day))}</span>
                    {eventTime(event.starts_at, null, event.all_day)}
                  </span>
                  <span className="min-w-0 grow">
                    <span className="block truncate text-sm font-medium">{event.title}</span>
                    <span className="mt-1 flex flex-wrap gap-1">
                      {event.occasion && <Badge variant="secondary">{capitalize(event.occasion)}</Badge>}
                      {event.plan_status === "accepted" ? (
                        <Badge variant="success"><CalendarCheck /> Outfit set</Badge>
                      ) : event.planned_items.length > 0 ? (
                        <Badge variant="outline">Outfit suggested</Badge>
                      ) : null}
                    </span>
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )
      ) : todayEvents.length === 0 ? (
        <p className="text-sm text-muted-foreground">Nothing on the calendar today.</p>
      ) : (
        <ul className="space-y-2">
          {todayEvents.map((event) => (
            <li key={event.id} className="flex items-start gap-3">
              <span className="mt-0.5 w-16 shrink-0 text-xs text-muted-foreground tabular-nums">{eventTime(event.starts_at, null, event.all_day)}</span>
              <div className="min-w-0">
                <p className="truncate text-sm font-medium">{event.title}</p>
                <div className="mt-1 flex flex-wrap gap-1">
                  {event.occasion && <Badge variant="secondary">{capitalize(event.occasion)}</Badge>}
                  {event.dress_code && <Badge variant="outline">{capitalize(event.dress_code)}</Badge>}
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

// --- Impact / insights teaser --------------------------------------------------------------

export function ImpactTeaser({ impactOn }: { impactOn: boolean }) {
  const impact = useResource<ImpactDashboard>(impactOn ? "/moat/impact?months=12" : null);

  if (!impactOn || impact.error) {
    return (
      <Link to="/insights" className="group flex items-center gap-3 rounded-2xl border bg-card p-4 transition-colors hover:border-primary/40">
        <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-primary/12 text-brand"><BarChart3 className="size-5" /></span>
        <span className="min-w-0 grow">
          <span className="block text-sm font-semibold">Your wardrobe insights</span>
          <span className="block text-xs text-muted-foreground">Most worn, forgotten pieces and cost per wear</span>
        </span>
        <ArrowRight className="size-4 text-muted-foreground transition-transform group-hover:translate-x-0.5" />
      </Link>
    );
  }

  const totals = impact.data?.totals;
  return (
    <section className="hero-surface-impact rounded-2xl border border-success/20 p-4" aria-labelledby="today-impact">
      <div className="mb-3 flex items-center justify-between">
        <h3 id="today-impact" className="flex items-center gap-2 text-sm font-semibold">
          <Leaf className="size-4 text-success" /> Your impact
        </h3>
        <Link to="/impact" className="text-xs font-medium text-brand hover:text-brand-soft">Details</Link>
      </div>
      {!totals ? (
        <div className="grid grid-cols-3 gap-3" aria-busy="true">
          {[0, 1, 2].map((key) => <Skeleton key={key} className="h-12" />)}
        </div>
      ) : (
        <dl className="grid grid-cols-3 gap-3">
          <div>
            <dt className="text-[11px] text-muted-foreground">CO₂e saved</dt>
            <dd className="text-lg font-semibold tabular-nums">{formatNumber(totals.co2e_saved_kg, 1)} kg</dd>
          </div>
          <div>
            <dt className="text-[11px] text-muted-foreground">Worn lately</dt>
            <dd className="text-lg font-semibold tabular-nums">{formatPercent(totals.utilisation_rate)}</dd>
          </div>
          <div>
            <dt className="text-[11px] text-muted-foreground">Cost / wear</dt>
            <dd className="text-lg font-semibold tabular-nums">{totals.average_cost_per_wear === null ? "–" : formatMoney(totals.average_cost_per_wear, 2)}</dd>
          </div>
        </dl>
      )}
    </section>
  );
}
