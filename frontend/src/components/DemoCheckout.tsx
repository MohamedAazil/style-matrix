import { Button } from "@/components/ui/button";
import { DemoBadge } from "@/components/ui/feature-states";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { EmptyState, PageLoading } from "@/components/ui/page-states";
import { useToast } from "@/context/ToastContext";
import { useApi } from "@/hooks/useApi";
import { ApiError, errorMessage } from "@/lib/apiError";
import { formatCents, notifyPlanChanged, type CheckoutSessionView } from "@/lib/money/api";
import { Check, CheckCircle2, Crown, CreditCard, Loader2, Lock, ReceiptText } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

type LoadState = { status: "loading" } | { status: "missing" } | { status: "failed" } | { status: "ready"; session: CheckoutSessionView };

export default function DemoCheckout() {
  const [searchParams] = useSearchParams();
  const sessionId = searchParams.get("session");
  const [state, setState] = useState<LoadState>({ status: "loading" });
  const [busy, setBusy] = useState<"confirm" | "cancel" | null>(null);
  const { apiJson, isReady } = useApi();
  const { showToast } = useToast();
  const navigate = useNavigate();

  useEffect(() => {
    if (!isReady || !sessionId) return;
    let isCurrent = true;
    apiJson<CheckoutSessionView>(`/money/billing/checkout/${encodeURIComponent(sessionId)}`)
      .then((session) => {
        if (isCurrent) setState({ status: "ready", session });
      })
      .catch((error) => {
        if (isCurrent) setState({ status: error instanceof ApiError && error.status === 404 ? "missing" : "failed" });
      });
    return () => {
      isCurrent = false;
    };
  }, [apiJson, isReady, sessionId]);

  if (!sessionId || state.status === "missing") {
    return (
      <EmptyState icon={ReceiptText} title="This checkout link isn't valid" description="Start again from the plans page.">
        <Button asChild><Link to="/pricing">See plans</Link></Button>
      </EmptyState>
    );
  }
  if (state.status === "failed") {
    return (
      <EmptyState icon={ReceiptText} title="Couldn't load your checkout" description="Please try again in a moment.">
        <Button variant="outline" onClick={() => window.location.reload()}>Try again</Button>
      </EmptyState>
    );
  }
  if (state.status === "loading") return <PageLoading />;

  const { session } = state;

  if (session.status === "completed") {
    return (
      <EmptyState icon={CheckCircle2} title="You're all set" description={`This checkout is complete and ${session.plan_name} is active.`}>
        <Button asChild><Link to="/pricing">Go to your plan</Link></Button>
      </EmptyState>
    );
  }
  if (session.status === "expired") {
    return (
      <EmptyState icon={ReceiptText} title="This checkout was canceled" description="No payment was made. You can start a new one any time.">
        <Button asChild><Link to="/pricing">See plans</Link></Button>
      </EmptyState>
    );
  }

  const confirm = async () => {
    setBusy("confirm");
    try {
      await apiJson(`/money/billing/checkout/${encodeURIComponent(session.session_id)}/confirm`, "POST");
      notifyPlanChanged();
      showToast(`Payment confirmed. Welcome to ${session.plan_name}!`);
      navigate("/pricing?checkout=success", { replace: true });
    } catch (error) {
      showToast(errorMessage(error, "Couldn't confirm the payment."), { isError: true });
      setBusy(null);
    }
  };

  const cancel = async () => {
    setBusy("cancel");
    try {
      await apiJson(`/money/billing/checkout/${encodeURIComponent(session.session_id)}/cancel`, "POST");
    } catch {
      // Leaving is fine even if the cancel did not register; the session simply stays open
    }
    navigate("/pricing?checkout=canceled", { replace: true });
  };

  const price = formatCents(session.price_cents, session.currency);

  return (
    <div className="mx-auto max-w-4xl">
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-2xl font-bold tracking-tight">Checkout</h2>
          <p className="mt-1 text-sm text-muted-foreground">Confirm your upgrade to {session.plan_name}.</p>
        </div>
        {session.mode === "demo" && <DemoBadge />}
      </div>

      <div className="grid gap-4 md:grid-cols-[1fr_1.1fr]">
        <section aria-labelledby="order-summary" className="rounded-2xl border bg-linear-to-br from-indigo-500/15 via-card to-rose-500/10 p-5 sm:p-6">
          <h3 id="order-summary" className="text-sm font-medium text-muted-foreground">Order summary</h3>
          <div className="mt-4 flex items-center gap-3">
            <div className="inline-flex size-11 items-center justify-center rounded-xl bg-linear-to-br from-indigo-500 to-rose-500 text-white">
              <Crown className="size-5" aria-hidden />
            </div>
            <div>
              <p className="font-semibold">Style Matrix {session.plan_name}</p>
              <p className="text-sm text-muted-foreground">Billed every {session.interval ?? "month"}</p>
            </div>
          </div>
          <ul className="mt-5 space-y-2">
            {session.highlights.map((highlight) => (
              <li key={highlight} className="flex items-start gap-2 text-sm">
                <Check className="mt-0.5 size-4 shrink-0 text-brand" aria-hidden />
                {highlight}
              </li>
            ))}
          </ul>
          <dl className="mt-6 space-y-2 border-t pt-4 text-sm">
            <div className="flex justify-between"><dt className="text-muted-foreground">{session.plan_name} monthly</dt><dd className="tabular-nums">{price}</dd></div>
            <div className="flex justify-between"><dt className="text-muted-foreground">Tax</dt><dd className="tabular-nums">{formatCents(0, session.currency)}</dd></div>
            <div className="flex justify-between text-base font-semibold"><dt>Due today</dt><dd className="tabular-nums">{price}</dd></div>
          </dl>
        </section>

        <section aria-labelledby="payment-heading" className="rounded-2xl border bg-card p-5 sm:p-6">
          <h3 id="payment-heading" className="flex items-center gap-2 font-semibold">
            <CreditCard className="size-4 text-muted-foreground" aria-hidden />
            Payment
          </h3>
          {session.mode === "demo" && (
            <p className="mt-3 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-warning">
              Demo checkout. No real payment is taken and no card details are collected.
            </p>
          )}
          <form
            className="mt-4 space-y-3"
            onSubmit={(event) => {
              event.preventDefault();
              confirm();
            }}
          >
            <fieldset disabled className="space-y-3 opacity-70">
              <div className="space-y-1.5">
                <Label htmlFor="demo-card">Card number</Label>
                <Input id="demo-card" value="4242 4242 4242 4242" readOnly autoComplete="off" />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1.5">
                  <Label htmlFor="demo-expiry">Expiry</Label>
                  <Input id="demo-expiry" value="12 / 34" readOnly autoComplete="off" />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="demo-cvc">CVC</Label>
                  <Input id="demo-cvc" value="123" readOnly autoComplete="off" />
                </div>
              </div>
            </fieldset>
            <Button type="submit" size="lg" className="w-full bg-linear-to-r from-indigo-500 to-rose-500 text-white hover:opacity-90" disabled={busy !== null}>
              {busy === "confirm" ? <Loader2 className="animate-spin" /> : <Lock />}
              Confirm and pay {price}
            </Button>
            <Button type="button" variant="ghost" className="w-full" disabled={busy !== null} onClick={cancel}>
              {busy === "cancel" && <Loader2 className="animate-spin" />}
              Cancel
            </Button>
            <p className="text-center text-[11px] text-muted-foreground">Cancel any time from the plans page.</p>
          </form>
        </section>
      </div>
    </div>
  );
}
