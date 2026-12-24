import StyleProfiles from "@/components/money/StyleProfiles";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DemoBadge, FeatureDemoBadge } from "@/components/ui/feature-states";
import { EmptyState, PageHeader } from "@/components/ui/page-states";
import { useToast } from "@/context/ToastContext";
import { useApi } from "@/hooks/useApi";
import { errorMessage } from "@/lib/apiError";
import {
  formatCents, notifyPlanChanged, openReturnedUrl, startCheckout,
  type BillingOverview, type Meter, type PlanInfo,
} from "@/lib/money/api";
import { Check, Crown, Gem, Loader2, PartyPopper, Settings2, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

const LIMIT_LABELS: Record<string, (limit: number | null) => string> = {
  tryons: (limit) => (limit == null ? "Unlimited try-ons" : `${limit} try-ons a month`),
  chat_messages: (limit) => (limit == null ? "Unlimited stylist chat" : `${limit} chat messages a day`),
  imports: (limit) => (limit == null ? "Unlimited order imports" : `${limit} order imports a month`),
  trips: (limit) => (limit == null ? "Unlimited trips" : `${limit} ${limit === 1 ? "trip" : "trips"}`),
  style_profiles: (limit) => (limit == null ? "Unlimited style profiles" : `${limit} style ${limit === 1 ? "profile" : "profiles"}`),
};

const formatDate = (value: string | null) =>
  value ? new Date(value).toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" }) : null;

function UsageMeter({ meter }: { meter: Meter }) {
  const unlimited = meter.limit == null;
  const percent = unlimited ? 100 : meter.limit === 0 ? 100 : Math.min(100, Math.round((meter.used / meter.limit!) * 100));
  const full = !unlimited && meter.used >= (meter.limit ?? 0);
  return (
    <div>
      <div className="mb-1.5 flex items-baseline justify-between gap-2 text-sm">
        <span>{meter.label}</span>
        <span className={`tabular-nums text-xs ${full ? "text-warning" : "text-muted-foreground"}`}>
          {unlimited ? `${meter.used} ${meter.period_label} · Unlimited` : `${meter.used} of ${meter.limit} ${meter.period_label}`}
        </span>
      </div>
      <div
        role="progressbar"
        aria-label={meter.label}
        aria-valuemin={0}
        aria-valuemax={unlimited ? undefined : meter.limit!}
        aria-valuenow={meter.used}
        aria-valuetext={unlimited ? `${meter.used}, unlimited` : `${meter.used} of ${meter.limit}`}
        className="h-2 overflow-hidden rounded-full bg-muted"
      >
        <div
          className={`h-full rounded-full ${unlimited ? "bg-linear-to-r from-indigo-500/60 to-rose-500/60" : full ? "bg-amber-400" : "bg-indigo-400"}`}
          style={{ width: `${unlimited ? 100 : percent}%` }}
        />
      </div>
    </div>
  );
}

function PlanCard({ plan, current, busy, onUpgrade }: {
  plan: PlanInfo;
  current: boolean;
  busy: boolean;
  onUpgrade: () => void;
}) {
  const pro = plan.id === "pro";
  return (
    <article
      aria-label={`${plan.name} plan`}
      className={`relative flex flex-col rounded-2xl border p-5 sm:p-6 ${
        pro ? "border-indigo-400/50 bg-linear-to-br from-indigo-500/15 via-card to-rose-500/10 shadow-lg shadow-indigo-500/10" : "bg-card"
      }`}
    >
      {pro && !current && (
        <Badge variant="pro" className="absolute -top-2.5 right-5"><Crown />Most popular</Badge>
      )}
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-lg font-semibold">{plan.name}</h3>
        {current && <Badge variant="success"><Check />Your plan</Badge>}
      </div>
      <p className="mt-3">
        <span className="text-4xl font-bold tracking-tight">{formatCents(plan.price_cents, plan.currency)}</span>
        <span className="ml-1 text-sm text-muted-foreground">/ {plan.interval}</span>
      </p>
      <ul className="mt-5 space-y-2.5 grow">
        {plan.highlights.map((highlight) => (
          <li key={highlight} className="flex items-start gap-2 text-sm">
            <Check className={`mt-0.5 size-4 shrink-0 ${pro ? "text-brand" : "text-success"}`} aria-hidden />
            {highlight}
          </li>
        ))}
      </ul>
      <details className="mt-4 text-xs text-muted-foreground">
        <summary className="cursor-pointer hover:text-foreground">All limits</summary>
        <ul className="mt-2 space-y-1">
          {Object.entries(plan.limits).map(([metric, limit]) => (
            <li key={metric}>{LIMIT_LABELS[metric]?.(limit) ?? `${metric}: ${limit ?? "Unlimited"}`}</li>
          ))}
        </ul>
      </details>
      <div className="mt-5">
        {pro && !current ? (
          <Button className="w-full bg-linear-to-r from-indigo-500 to-rose-500 text-white hover:opacity-90" disabled={busy} onClick={onUpgrade}>
            {busy ? <Loader2 className="animate-spin" /> : <Crown />}
            Upgrade to Pro
          </Button>
        ) : (
          <Button className="w-full" variant="outline" disabled>
            {current ? "Current plan" : "Included"}
          </Button>
        )}
      </div>
    </article>
  );
}

export default function Pricing() {
  const [data, setData] = useState<BillingOverview | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [banner, setBanner] = useState<"success" | "canceled" | null>(null);
  const [searchParams, setSearchParams] = useSearchParams();
  const manageRef = useRef<HTMLElement>(null);
  const { apiJson, isReady } = useApi();
  const { showToast } = useToast();
  const navigate = useNavigate();

  const load = useCallback(() => {
    apiJson<BillingOverview>("/money/billing")
      .then((response) => {
        setData(response);
        setFailed(false);
      })
      .catch((error) => {
        console.error(error);
        setFailed(true);
      });
  }, [apiJson]);

  useEffect(() => {
    if (isReady) load();
  }, [isReady, load]);

  // Coming back from checkout or the billing portal
  const checkout = searchParams.get("checkout");
  const portal = searchParams.get("portal");
  useEffect(() => {
    if (checkout !== "success" && checkout !== "canceled") return;
    const timer = window.setTimeout(() => {
      setBanner(checkout);
      if (checkout === "success") {
        notifyPlanChanged();
        showToast("You're on Pro. Enjoy everything unlocked!");
      }
      setSearchParams((params) => {
        params.delete("checkout");
        return params;
      }, { replace: true });
    }, 0);
    return () => window.clearTimeout(timer);
  }, [checkout, showToast, setSearchParams]);

  useEffect(() => {
    if (portal && data) manageRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [portal, data]);

  const upgrade = async () => {
    setBusy("upgrade");
    try {
      await startCheckout(apiJson, navigate);
    } catch (error) {
      showToast(errorMessage(error, "Couldn't start checkout. Please try again."), { isError: true });
    } finally {
      setBusy(null);
    }
  };

  const change = async (key: string, path: string, body: unknown, message: string) => {
    setBusy(key);
    try {
      setData(await apiJson<BillingOverview>(path, "POST", body));
      notifyPlanChanged();
      showToast(message);
    } catch (error) {
      showToast(errorMessage(error), { isError: true });
    } finally {
      setBusy(null);
    }
  };

  const openPortal = async () => {
    setBusy("portal");
    try {
      const { url } = await apiJson<{ url: string }>("/money/billing/portal", "POST");
      openReturnedUrl(url, navigate);
    } catch (error) {
      showToast(errorMessage(error), { isError: true });
    } finally {
      setBusy(null);
    }
  };

  if (failed) {
    return (
      <div>
        <PageHeader title="Plans" description="Free covers the basics. Pro unlocks everything." />
        <EmptyState icon={Gem} title="Couldn't load your plan" description="Please try again in a moment.">
          <Button variant="outline" onClick={load}>Try again</Button>
        </EmptyState>
      </div>
    );
  }

  const isPro = data?.plan === "pro";
  const subscription = data?.subscription;
  const demo = data?.mode === "demo";
  const periodEnd = formatDate(subscription?.current_period_end ?? null);

  return (
    <div className="space-y-8">
      <PageHeader title="Plans" description="Free covers the basics. Pro unlocks everything.">
        <FeatureDemoBadge feature="billing" />
      </PageHeader>

      {banner && (
        <div role="status" className={`flex items-start gap-3 rounded-2xl border p-4 ${
          banner === "success" ? "border-indigo-400/50 bg-linear-to-r from-indigo-500/20 to-rose-500/15" : "bg-card"
        }`}>
          {banner === "success" ? <PartyPopper className="size-5 text-highlight shrink-0" aria-hidden /> : <X className="size-5 text-muted-foreground shrink-0" aria-hidden />}
          <div className="grow text-sm">
            <p className="font-semibold">{banner === "success" ? "Welcome to Pro!" : "Checkout canceled"}</p>
            <p className="text-muted-foreground">
              {banner === "success"
                ? "Unlimited try-ons, stylist chat, trips and style profiles are now on."
                : "No charge was made. You can upgrade any time."}
            </p>
          </div>
          <Button size="icon-sm" variant="ghost" aria-label="Dismiss" onClick={() => setBanner(null)}><X /></Button>
        </div>
      )}

      {!data ? (
        <div aria-busy="true" aria-label="Loading" className="grid gap-4 md:grid-cols-2">
          {Array.from({ length: 2 }, (_, index) => <div key={index} className="h-96 rounded-2xl border skeleton" />)}
        </div>
      ) : (
        <>
          <div className="grid gap-4 md:grid-cols-2">
            {data.plans.map((plan) => (
              <PlanCard key={plan.id} plan={plan} current={plan.id === data.plan} busy={busy === "upgrade"} onUpgrade={upgrade} />
            ))}
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <section aria-labelledby="usage-heading" className="rounded-2xl border bg-card p-4 sm:p-6">
              <h3 id="usage-heading" className="mb-4 font-semibold">Your usage</h3>
              <div className="space-y-4">
                {data.meters.map((meter) => <UsageMeter key={meter.metric} meter={meter} />)}
              </div>
            </section>

            <section ref={manageRef} aria-labelledby="manage-heading" className="scroll-mt-24 rounded-2xl border bg-card p-4 sm:p-6">
              <div className="mb-4 flex items-center justify-between gap-2">
                <h3 id="manage-heading" className="flex items-center gap-2 font-semibold">
                  <Settings2 className="size-4 text-muted-foreground" aria-hidden />
                  Subscription
                </h3>
                {demo && <DemoBadge />}
              </div>
              {isPro && subscription ? (
                <div className="space-y-4">
                  <div className="rounded-xl bg-muted/40 p-3 text-sm">
                    <p className="flex items-center gap-2 font-medium">
                      <Badge variant="pro"><Crown />Pro</Badge>
                      {subscription.status === "past_due" ? <Badge variant="destructive">Payment overdue</Badge> : null}
                    </p>
                    <p className="mt-2 text-muted-foreground">
                      {subscription.cancel_at_period_end
                        ? `Ends on ${periodEnd ?? "the end of this period"}. You keep Pro until then.`
                        : periodEnd ? `Renews on ${periodEnd}.` : "Renews monthly."}
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {subscription.has_portal && (
                      <Button variant="outline" size="sm" disabled={busy !== null} onClick={openPortal}>
                        {busy === "portal" && <Loader2 className="animate-spin" />}
                        Manage billing
                      </Button>
                    )}
                    {demo && (subscription.cancel_at_period_end ? (
                      <Button size="sm" disabled={busy !== null}
                        onClick={() => change("resume", "/money/billing/resume", undefined, "Your Pro plan will keep renewing")}>
                        {busy === "resume" && <Loader2 className="animate-spin" />}
                        Keep Pro
                      </Button>
                    ) : (
                      <Button variant="outline" size="sm" disabled={busy !== null}
                        onClick={() => change("cancel", "/money/billing/cancel", { immediately: false }, "Pro will end at the close of this period")}>
                        {busy === "cancel" && <Loader2 className="animate-spin" />}
                        Cancel at period end
                      </Button>
                    ))}
                    {demo && (
                      <Button variant="ghost" size="sm" disabled={busy !== null} className="text-muted-foreground"
                        onClick={() => {
                          if (window.confirm("Switch back to the Free plan right now? (Demo only)")) {
                            change("downgrade", "/money/billing/cancel", { immediately: true }, "You're back on the Free plan");
                          }
                        }}>
                        {busy === "downgrade" && <Loader2 className="animate-spin" />}
                        Downgrade now
                      </Button>
                    )}
                  </div>
                </div>
              ) : (
                <div className="space-y-3 text-sm">
                  <p className="text-muted-foreground">
                    You're on the Free plan. Pro is {formatCents(data.plans.find((plan) => plan.id === "pro")?.price_cents ?? 0)} a month and you can cancel any time.
                  </p>
                  <Button size="sm" disabled={busy !== null} onClick={upgrade}>
                    {busy === "upgrade" ? <Loader2 className="animate-spin" /> : <Crown />}
                    Upgrade to Pro
                  </Button>
                  {demo && <p className="text-xs text-muted-foreground">Demo mode: checkout is simulated and no payment is taken.</p>}
                </div>
              )}
            </section>
          </div>
        </>
      )}

      <StyleProfiles />
    </div>
  );
}
